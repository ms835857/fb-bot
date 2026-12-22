"""Reusable, per-post publication queue for the isolated NextHaul workspace."""

import hashlib
import logging
import re
import time
from datetime import datetime

from .next_haul_meta import MetaRequestError, PHOTO_EXTENSIONS, PHOTO_LIMIT, post_caption, send_photo_post, send_text_post
from .next_haul_photo import PhotoPilot
from .next_haul_pilot import PKT, TextPilot, pilot_page_token, verify_text_post
from .next_haul_reel import CHECKABLE, WRITABLE, ReelPilot, reel_spec

PILOT_SOURCES = ("text_pilot", "scheduled_text_pilot", "photo_pilot", "reel_pilot")
MIN_LEAD = 600
MAX_LEAD = 75 * 86400


class FacebookQueue:
    def __init__(self, workspace):
        self.workspace = workspace
        with workspace.connect() as db:
            # Legacy rows remain authoritative for their existing verification paths.
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS facebook_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    draft_id INTEGER NOT NULL UNIQUE REFERENCES drafts(id),
                    title TEXT NOT NULL, revision INTEGER NOT NULL, approved_hash TEXT NOT NULL,
                    caption TEXT NOT NULL, asset_id TEXT REFERENCES assets(id), sha256 TEXT, spec TEXT,
                    page_id TEXT NOT NULL, version TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('text','photo','reel')),
                    scheduled_at INTEGER, status TEXT NOT NULL DEFAULT 'ready',
                    approved_at INTEGER NOT NULL DEFAULT (unixepoch()), checked_at INTEGER,
                    remote_id TEXT, photo_id TEXT, post_id TEXT, video_id TEXT, permalink TEXT
                );
                CREATE VIEW IF NOT EXISTS next_haul_pilot_history AS
                    SELECT 'text_pilot' AS source, draft_id, revision, caption, page_id, version,
                           status, remote_id, NULL AS asset_id, NULL AS media_id,
                           NULL AS scheduled_at, permalink, 'text' AS kind
                      FROM text_pilot
                    UNION ALL
                    SELECT 'scheduled_text_pilot', draft_id, revision, caption, page_id, version,
                           status, remote_id, NULL, NULL, scheduled_at, permalink, 'text'
                      FROM scheduled_text_pilot
                    UNION ALL
                    SELECT 'photo_pilot', draft_id, revision, caption, page_id, version,
                           status, post_id, asset_id, photo_id, scheduled_at, permalink, 'photo'
                      FROM photo_pilot
                    UNION ALL
                    SELECT 'reel_pilot', draft_id, revision, caption, page_id, version,
                           status, video_id, asset_id, video_id, NULL, permalink, 'reel'
                      FROM reel_pilot;
                CREATE TABLE IF NOT EXISTS facebook_queue_issue (
                    queue_id INTEGER PRIMARY KEY REFERENCES facebook_queue(id) ON DELETE CASCADE,
                    issue TEXT NOT NULL, observed_at INTEGER NOT NULL
                );
                COMMIT;
            """)

    @staticmethod
    def snapshot(db):
        jobs = [dict(row) for row in db.execute("""
            SELECT queue.*, issue.issue, issue.observed_at FROM facebook_queue queue
            LEFT JOIN facebook_queue_issue issue ON issue.queue_id=queue.id ORDER BY queue.id DESC
        """)]
        history = [dict(row) for row in db.execute("""
            SELECT history.*, drafts.title FROM next_haul_pilot_history history
            JOIN drafts ON drafts.id=history.draft_id WHERE history.status!='ready'
            ORDER BY history.draft_id DESC, history.source
        """)]
        return {"jobs": jobs, "history": history}

    @staticmethod
    def guard_legacy(db, draft_id, source):
        if source not in PILOT_SOURCES:
            raise ValueError("Unknown NextHaul pilot.")
        if db.execute("SELECT 1 FROM facebook_queue WHERE draft_id=?", (draft_id,)).fetchone() or db.execute(
            "SELECT 1 FROM next_haul_pilot_history WHERE draft_id=? AND source<>? AND status!='ready'",
            (draft_id, source),
        ).fetchone():
            raise ValueError("This draft already has a publication in the NextHaul queue or history.")

    @staticmethod
    def guard_edit(db, draft_id):
        if db.execute("SELECT 1 FROM facebook_queue WHERE draft_id=?", (draft_id,)).fetchone():
            raise ValueError("Remove the queue approval before editing. Submitted posts keep their recorded revision.")
        if db.execute("SELECT 1 FROM next_haul_pilot_history WHERE draft_id=? AND status!='ready'",
                      (draft_id,)).fetchone():
            raise ValueError("This draft has publishing history. Create a new draft for a new post.")

    @staticmethod
    def _draft(db, draft_id):
        return db.execute("""
            SELECT drafts.*, assets.sha256, assets.mime, assets.bytes, assets.public_credit
              FROM drafts LEFT JOIN assets ON assets.id=drafts.asset_id WHERE drafts.id=?
        """, (draft_id,)).fetchone()

    @staticmethod
    def _schedule(at):
        if at is not None and not MIN_LEAD < at - time.time() <= MAX_LEAD:
            raise ValueError("Choose a time more than 10 minutes ahead and within 75 days.")

    @staticmethod
    def validate_item(item):
        draft_id = item.get("draft_id")
        if type(draft_id) is not int or not 1 <= draft_id < 10**15 or type(item.get("revision")) is not int:
            raise ValueError("Choose the current drafts.")

    @classmethod
    def batch_items(cls, data):
        items = data.get("items")
        if data.get("confirmed") is not True or not isinstance(items, list) or not 1 <= len(items) <= 75:
            raise ValueError("Confirm a selection of up to 75 drafts.")
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Choose the current drafts.")
            cls.validate_item(item)
        if len({item["draft_id"] for item in items}) != len(items):
            raise ValueError("Select each draft only once.")
        return items

    def _verified_page(self, data):
        page = self.workspace.meta.status()
        if (not page["verified_at"] or not page["page_id"] or page["page_id"] != data.get("page_id")
                or page["version"] != data.get("version")):
            raise ValueError("Verify and review the destination NextHaul Page.")
        return page

    def stage(self, data):
        self.validate_item(data)
        if data.get("confirmed") is not True:
            raise ValueError("Review and approve the exact caption, media, Page and timing.")
        local_time = data.get("scheduled_local")
        scheduled_at = TextPilot._parse_schedule(local_time) if local_time is not None else None
        self._schedule(scheduled_at)
        with self.workspace.meta.lock, self.workspace.connect() as db:
            page = self._verified_page(data)
            db.execute("BEGIN IMMEDIATE")
            self._stage(db, data, page, scheduled_at, data.get("rights_confirmed"))

    def stage_batch(self, data):
        items = self.batch_items(data)
        times = [TextPilot._parse_schedule(item.get("scheduled_local")) for item in items]
        days = {datetime.fromtimestamp(at, PKT).date() for at in times}
        if len(days) != len(items):
            raise ValueError("Use only one post per Pakistan calendar day.")
        with self.workspace.meta.lock, self.workspace.connect() as db:
            page = self._verified_page(data)
            db.execute("BEGIN IMMEDIATE")
            occupied = db.execute("""
                SELECT scheduled_at FROM facebook_queue WHERE scheduled_at IS NOT NULL
                UNION SELECT scheduled_at FROM next_haul_pilot_history WHERE scheduled_at IS NOT NULL AND status!='ready'
            """)
            if any(datetime.fromtimestamp(row[0], PKT).date() in days for row in occupied):
                raise ValueError("One of these dates already has a NextHaul post. Reload the schedule preview.")
            for item, at in zip(items, times):
                self._schedule(at)
                self._stage(db, item, page, at, data.get("rights_confirmed"))

    def _stage(self, db, item, page, scheduled_at, rights_confirmed):
        draft_id, revision = item["draft_id"], item["revision"]
        draft = self._draft(db, draft_id)
        if not draft or draft["revision"] != revision or not draft["approved_hash"]:
            raise ValueError("Approve the current draft in the review queue first.")
        if db.execute("SELECT 1 FROM next_haul_pilot_history WHERE draft_id=? AND status!='ready'",
                      (draft_id,)).fetchone() or db.execute(
                          "SELECT 1 FROM facebook_queue WHERE draft_id=?", (draft_id,)
                      ).fetchone():
            raise ValueError("This draft already has a publication in the NextHaul queue or history.")
        kind, spec = "text", None
        if draft["asset_id"]:
            if rights_confirmed is not True:
                raise ValueError("Confirm your permission to use the attached media.")
            mime = draft["mime"]
            if mime == "video/mp4":
                if scheduled_at is not None:
                    raise ValueError("Reels are available for immediate publishing.")
                kind = "reel"
                spec = reel_spec(self.workspace.media / draft["asset_id"])
            elif mime in PHOTO_EXTENSIONS and 0 < draft["bytes"] <= PHOTO_LIMIT:
                kind = "photo"
            else:
                raise ValueError("Use a JPEG or PNG up to 10 MB, or a supported Reel.")
            with (self.workspace.media / draft["asset_id"]).open("rb") as asset:
                if hashlib.file_digest(asset, "sha256").hexdigest() != draft["sha256"]:
                    raise ValueError("The attached file changed. Attach a verified copy.")
        db.execute("""
            INSERT INTO facebook_queue(draft_id,title,revision,approved_hash,caption,asset_id,sha256,
                                       spec,page_id,version,kind,scheduled_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """, (draft_id, draft["title"], revision, draft["approved_hash"], post_caption(draft), draft["asset_id"],
              draft["sha256"], spec, page["page_id"], page["version"], kind, scheduled_at))

    def run(self, data):
        job_id = data.get("id")
        action = data.get("action")
        if type(job_id) is not int or not 1 <= job_id < 10**15 or action not in ("submit", "check", "withdraw"):
            raise ValueError("Choose a queue item and action.")
        with self.workspace.meta.lock:
            with self.workspace.connect() as db:
                job = db.execute("SELECT * FROM facebook_queue WHERE id=?", (job_id,)).fetchone()
                if not job:
                    raise ValueError("This queue item is unavailable. Reload the workspace.")
                if action == "withdraw":
                    if not db.execute("DELETE FROM facebook_queue WHERE id=? AND status='ready'", (job_id,)).rowcount:
                        raise ValueError("Only queue approvals that have never been submitted can be removed.")
                    return
            kind, state = job["kind"], job["status"]
            if action == "check":
                allowed = CHECKABLE if kind == "reel" else {"accepted", "scheduled"}
                if state not in allowed:
                    raise ValueError("This item has no pending Meta status check.")
            elif data.get("confirmed") is not True or state not in (WRITABLE if kind == "reel" else {"ready"}):
                raise ValueError("This item is already submitted or needs explicit confirmation.")
            try:
                if action == "check":
                    self._check(job)
                else:
                    self._submit(job)
            except (ValueError, OSError) as exc:
                self._record_issue(job_id, exc)
                raise
            with self.workspace.connect() as db:
                db.execute("DELETE FROM facebook_queue_issue WHERE queue_id=?", (job_id,))

    def _record_issue(self, job_id, error):
        with self.workspace.connect() as db:
            status = db.execute("SELECT status FROM facebook_queue WHERE id=?", (job_id,)).fetchone()[0]
            meta_error = error if isinstance(error, MetaRequestError) else error.__cause__
            code = meta_error.code if isinstance(meta_error, MetaRequestError) else None
            issue = {190: "reauthorize", 10: "permissions", 200: "permissions", 283: "permissions"}.get(code)
            if issue is None:
                if status in ("sending", "starting"):
                    issue = "unknown_submission"
                elif status == "ready":
                    issue = "preflight"
                else:
                    issue = "verification_pending"
            db.execute("""
                INSERT INTO facebook_queue_issue VALUES(?,?,?)
                ON CONFLICT(queue_id) DO UPDATE SET issue=excluded.issue,observed_at=excluded.observed_at
            """, (job_id, issue, int(time.time())))

    def _submit(self, job):
        job_id, kind = job["id"], job["kind"]
        version, page_id, at = job["version"], job["page_id"], job["scheduled_at"]
        with self.workspace.connect() as db:
            if tuple(db.execute("SELECT paused,dry_run FROM settings").fetchone()) != (0, 0):
                raise ValueError("Turn off pause and dry runs before submitting to Meta.")
        if self.workspace.meta.status()["version"] != version:
            raise ValueError("The Graph API version changed. Review and approve the queue item again.")
        self._schedule(at)
        token = pilot_page_token(self.workspace, version, page_id, "")
        if kind == "reel":
            ReelPilot(self.workspace, queue_id=job_id)._publish(job, token)
            return
        with self.workspace.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if tuple(db.execute("SELECT paused,dry_run FROM settings").fetchone()) != (0, 0):
                raise ValueError("Turn off pause and dry runs before submitting to Meta.")
            draft = self._draft(db, job["draft_id"])
            if not draft or post_caption(draft) != job["caption"] or any(draft[key] != job[key] for key in (
                "revision", "asset_id", "sha256", "approved_hash"
            )):
                raise ValueError("The draft changed after queue approval.")
            if kind == "photo":
                with (self.workspace.media / job["asset_id"]).open("rb") as asset:
                    image = asset.read(PHOTO_LIMIT + 1)
                if len(image) > PHOTO_LIMIT or hashlib.sha256(image).hexdigest() != job["sha256"]:
                    raise ValueError("The approved image changed.")
            self._schedule(at)
            if not db.execute("UPDATE facebook_queue SET status='sending' WHERE id=? AND status='ready'",
                              (job_id,)).rowcount:
                raise ValueError("This queue item was already submitted.")

        options = {"scheduled_at": at} if at is not None else {}
        try:
            if kind == "photo":
                result = send_photo_post(version, page_id, token, job["caption"], draft["mime"], image, **options)
                photo_id = result.get("id")
                if not isinstance(photo_id, str) or not re.fullmatch(r"[0-9]{1,30}", photo_id):
                    raise ValueError("Meta returned no usable photo ID.")
                ids = (None, PhotoPilot._post_id(result.get("post_id"), page_id), photo_id)
            else:
                result = send_text_post(version, page_id, token, job["caption"], **options)
                remote_id = PhotoPilot._post_id(result.get("id"), page_id)
                if not remote_id:
                    raise ValueError("Meta returned no usable post ID.")
                ids = (remote_id, None, None)
        except ValueError as exc:
            raise ValueError(f"A submission was attempted. Check Meta Business Suite before taking action. {exc}") from exc
        with self.workspace.connect() as db:
            db.execute("""
                UPDATE facebook_queue SET status='accepted', remote_id=?, post_id=?, photo_id=? WHERE id=?
            """, (*ids, job_id))
            accepted = db.execute("SELECT * FROM facebook_queue WHERE id=?", (job_id,)).fetchone()
        self._check(accepted, token)

    def _check(self, job, token=None):
        try:
            if token is None:
                token = pilot_page_token(self.workspace, job["version"], job["page_id"], "")
            if job["kind"] == "reel":
                ReelPilot(self.workspace, queue_id=job["id"])._check(job, token)
            elif job["kind"] == "photo":
                PhotoPilot(self.workspace, queue_id=job["id"])._verify(job, token)
            else:
                status, permalink = verify_text_post(job, token)
                if status == "verified" and job["scheduled_at"] is not None and job["scheduled_at"] > time.time():
                    raise ValueError("Meta reports the post is already published before the approved time. Check the Page.")
                with self.workspace.connect() as db:
                    db.execute("UPDATE facebook_queue SET status=?,permalink=? WHERE id=?",
                               (status, permalink, job["id"]))
        finally:
            with self.workspace.connect() as db:
                db.execute("UPDATE facebook_queue SET checked_at=? WHERE id=?", (int(time.time()), job["id"]))

    def reconcile(self):
        now = int(time.time())
        with self.workspace.connect() as db:
            jobs = db.execute("""
                SELECT id FROM facebook_queue
                 WHERE (status='accepted' OR (status='scheduled' AND scheduled_at<=?)
                        OR (status IN ('processing','finishing','uploading') AND video_id IS NOT NULL))
                   AND COALESCE(checked_at,0)<=?
                 ORDER BY COALESCE(checked_at,0), id LIMIT 8
            """, (now, now - 300)).fetchall()
        for job in jobs:
            try:
                self.run({"id": job["id"], "action": "check"})
            except (ValueError, OSError):
                logging.getLogger(__name__).warning("NextHaul queue verification pending for item %d.", job["id"])
