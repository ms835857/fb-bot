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

from .instagram import daily_slot


class Jobs:
    def __init__(self, dashboard):
        self.app = dashboard
        with dashboard.connect() as db:
            if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise RuntimeError("Dispatch requires SQLite WAL support.")
            sql = Path(__file__).with_name("migrations") / "0002_jobs.sql"
            db.executescript("BEGIN IMMEDIATE;\n" + sql.read_text() + "\nCOMMIT;")

    def due(self, db, now):
        settings = db.execute("SELECT * FROM settings").fetchone()
        slot = settings["last_attempt"] + settings["hours"] * 3600
        if self.app.key and settings["hours"] and slot <= now:
            yield "post-drafts", slot, {"brief": settings["brief"]}
        for kind, timer in (("friends", "friend_schedule"), ("groups", "group_schedule")):
            row = db.execute(f"SELECT next_run FROM {timer} WHERE state='active'").fetchone()
            if row and row[0] is not None and row[0] <= now:
                yield kind, row[0], {}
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
                post = db.execute("SELECT id,caption,media,audio_id,audio_volume FROM ig_posts "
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
            return db.execute("""UPDATE jobs SET state='claimed',attempts=attempts+1,fence=?,lease_until=?,
                              updated_at=? WHERE id=(SELECT id FROM jobs WHERE state='queued' AND next_run_at<=?
                              ORDER BY next_run_at,id LIMIT 1) RETURNING *""",
                              (uuid4().hex, now+90, now, now)).fetchone()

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
            active = any(self.identity(k,s,p)==job["idempotency_key"] for k,s,p in self.due(db, now))
            if not active:
                self.transition(db, job, 'claimed', 'cancelled')
                return
            if kind == 'instagram-publishing' and now-job["next_run_at"] > 7200:
                self.transition(db, job, 'claimed', 'missed')
                return
            if not self.transition(db, job, 'claimed', 'executing'):
                return
            if kind in ('friends', 'groups'):
                timer = 'friend_schedule' if kind=='friends' else 'group_schedule'
                db.execute(f"UPDATE {timer} SET state='paused',next_run=NULL,note=?",
                           ("Scheduled cleanup is ready for manual review.",))
                self.transition(db, job, 'executing', 'needs_review')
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
                self.app.instagram.publish(post["id"], scheduled=True, expected=post)
                with self.app.connect() as db:
                    result = db.execute("SELECT state FROM ig_posts WHERE id=?", (post["id"],)).fetchone()
                state = {'published':'done','review':'needs_review','approved':'queued'}.get(result[0] if result else '', 'cancelled')
            else:
                raise ValueError("Unknown job kind")
        except Exception as exc:
            state = 'needs_review' if kind == 'instagram-publishing' else 'failed'
            error = type(exc).__name__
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
