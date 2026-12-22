"""Persistent scheduled work. Times are UTC epoch seconds."""
import hashlib
import json
import logging
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import approvals
from .instagram import daily_slot


class Jobs:
    def __init__(self, dashboard):
        self.app = dashboard
        with dashboard.connect() as db:
            if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise RuntimeError("Dispatch requires SQLite WAL support.")
            sql = Path(__file__).with_name("migrations") / "0002_jobs.sql"
            db.executescript("BEGIN IMMEDIATE;\n" + sql.read_text() + "\nCOMMIT;")
            db.execute("UPDATE jobs SET state='cancelled',updated_at=unixepoch() "
                       "WHERE kind IN ('friends','groups') AND state NOT IN ('done','cancelled','failed')")

    def due(self, db, now):
        settings = db.execute("SELECT * FROM settings").fetchone()
        slot = settings["last_attempt"] + settings["hours"] * 3600
        if self.app.key and settings["hours"] and slot <= now:
            yield "post-drafts", slot, {"brief": settings["brief"]}
        ig = self.app.instagram
        if ig.awake and ig.token:
            for delay in (3600, 86400, 604800):
                for post in db.execute("SELECT id,published_at FROM ig_posts WHERE state='published' "
                                       "AND published_at IS NOT NULL AND published_at+?<=? "
                                       "AND (published_id IS NOT NULL OR external_url IS NOT NULL)", (delay, now)):
                    yield "instagram-insights", post["published_at"] + delay, {"id": post["id"]}
            settings = db.execute("SELECT * FROM ig_settings").fetchone()
            zone = ZoneInfo(settings["timezone"])
            day = datetime.fromtimestamp(now, zone).date()
            clock = datetime.strptime(settings["post_at"], "%H:%M").time()
            slot = daily_slot(day, clock, zone).timestamp()
            if slot <= now and settings["last_day"] != day.isoformat():
                post = db.execute("SELECT id,caption,media,audio_id,audio_volume,approved_at,approved_payload_hash FROM ig_posts "
                                  "WHERE state='approved' AND delivery='api' ORDER BY id LIMIT 1").fetchone()
                if post:
                    yield "instagram-publishing", slot, dict(post)

    @staticmethod
    def identity(kind, slot, payload):
        encoded = json.dumps([kind, slot, payload], sort_keys=True)
        return hashlib.sha256(encoded.encode()).hexdigest()

    def claim(self):
        with self.app.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            db.execute("""UPDATE jobs SET state=CASE WHEN state='executing' THEN 'needs_review'
                       WHEN attempts>=max_attempts THEN 'failed' ELSE 'queued' END,
                       fence=NULL,lease_until=NULL,updated_at=?,last_error='Lease expired'
                       WHERE state IN ('claimed','executing') AND lease_until<=?""", (now, now))
            for kind, slot, payload in self.due(db, now):
                state = 'missed' if kind == 'instagram-publishing' and now-slot > 7200 else 'queued'
                db.execute("""INSERT INTO jobs(kind,payload_json,state,next_run_at,idempotency_key,created_at,updated_at)
                           VALUES(?,?,?,?,?,?,?) ON CONFLICT(idempotency_key) DO NOTHING""",
                           (kind, json.dumps(payload), state, slot, self.identity(kind, slot, payload), now, now))
            enabled = db.execute("SELECT automation_master FROM settings").fetchone()[0]
            before, after = ("paused_by_operator", "queued") if enabled else ("queued", "paused_by_operator")
            db.execute("UPDATE jobs SET state=?,updated_at=? WHERE kind='instagram-publishing' AND state=?",
                       (after, now, before))
            return db.execute("""UPDATE jobs SET state='claimed',attempts=attempts+1,fence=?,lease_until=?,
                              updated_at=? WHERE id=(SELECT id FROM jobs WHERE state='queued' AND next_run_at<=?
                              AND (kind!='instagram-insights' OR ?) ORDER BY next_run_at,id LIMIT 1) RETURNING *""",
                              (uuid4().hex, now+90, now, now, bool(self.app.instagram.awake and self.app.instagram.token))).fetchone()

    def transition(self, db, job, before, after, error=None):
        now = time.time()
        return db.execute("""UPDATE jobs SET state=?,last_error=?,updated_at=?,lease_until=?
                          WHERE id=? AND fence=? AND state=? AND lease_until>?""",
                          (after, error, now, now+90 if after=='executing' else None,
                           job["id"], job["fence"], before, now)).rowcount

    def execute(self, job):
        kind = job["kind"]
        with self.app.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            if kind == "instagram-publishing" and not db.execute("SELECT automation_master FROM settings").fetchone()[0]:
                self.transition(db, job, "claimed", "paused_by_operator")
                return
            if kind == "instagram-publishing":
                payload = json.loads(job["payload_json"])
                post = db.execute("SELECT * FROM ig_posts WHERE id=?", (payload["id"],)).fetchone()
                if post and post["state"] == "approved":
                    try:
                        approvals.gate(db, post, self.app.instagram.account)
                    except ValueError as exc:
                        self.transition(db, job, "claimed", "needs_review", str(exc))
                        db.execute("UPDATE ig_posts SET state='draft',result=? WHERE id=?", (str(exc), post["id"]))
                        return
            active = any(self.identity(k,s,p)==job["idempotency_key"] for k,s,p in self.due(db, now))
            if not active:
                self.transition(db, job, 'claimed', 'cancelled')
                return
            if kind == 'instagram-publishing' and now-job["next_run_at"] > 7200:
                self.transition(db, job, 'claimed', 'missed')
                return
            if not self.transition(db, job, 'claimed', 'executing'):
                return

        finished = threading.Event()
        heartbeat = threading.Thread(target=self.renew, args=(job, finished), daemon=True)
        heartbeat.start()
        state, error = 'done', None
        try:
            if kind == 'post-drafts':
                if self.app.generate(scheduled=True) is None:
                    state = 'queued'
            elif kind == 'instagram-insights':
                self.app.instagram.refresh_insights(json.loads(job['payload_json']))
            elif kind == 'instagram-publishing':
                post = json.loads(job["payload_json"])
                outcome = self.app.instagram.publish(post["id"], scheduled=True, expected=post, job_id=job["id"])
                with self.app.connect() as db:
                    result = db.execute("SELECT state FROM ig_posts WHERE id=?", (post["id"],)).fetchone()
                if outcome and outcome.get('dry_run'):
                    error = 'DRY_RUN'
                state = 'done' if outcome and outcome.get('dry_run') else {'published':'done','review':'needs_review','approved':'queued'}.get(result[0] if result else '', 'cancelled')
            else:
                raise ValueError("Unknown job kind")
        except Exception as exc:
            state = 'needs_review' if kind == 'instagram-publishing' else 'failed'
            error = str(exc) if str(exc) == "APPROVAL_HASH_MISMATCH" else type(exc).__name__
        finally:
            finished.set()
            heartbeat.join()
        with self.app.connect() as db:
            self.transition(db, job, 'executing', 'failed' if state=='queued' and job["attempts"]>=job["max_attempts"] else state, error)

    def renew(self, job, finished):
        while not finished.wait(20):
            with self.app.connect() as db:
                now = time.time()
                if not db.execute("""UPDATE jobs SET lease_until=? WHERE id=? AND fence=?
                                  AND state='executing' AND lease_until>?""",
                                  (now+90, job["id"], job["fence"], now)).rowcount:
                    return

    def run(self, lifecycle):
        while lifecycle.snapshot()["state"] != "stopped":
            try:
                job = lifecycle.take(self.claim)
                if job:
                    try:
                        self.execute(job)
                    finally:
                        lifecycle.finish()
                    continue
            except sqlite3.Error:
                logging.getLogger(__name__).exception("Scheduler database error")
            lifecycle.wait()
