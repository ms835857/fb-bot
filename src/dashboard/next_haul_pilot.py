"""One approved text-post test, with a durable send reservation and read-only recovery."""

import re
import time
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .next_haul_meta import discover_page, graph_get, send_text_post, validate_token, verified_page_name

PKT = ZoneInfo("Asia/Karachi")


def pilot_page_token(workspace, version, page_id, token):
    if workspace.meta.status()["page_id"] != page_id:
        raise ValueError("The connected Page differs from the approved destination.")
    page_token = (discover_page(version, validate_token(token), page_id, publishing=True) if token
                  else workspace.publishing.token_for(page_id))
    verified_page_name(version, page_id, page_token)
    return page_token


def valid_facebook_permalink(value):
    link = urlsplit(value) if isinstance(value, str) else None
    return link is not None and link.scheme == "https" and link.netloc in (
        "www.facebook.com", "facebook.com", "m.facebook.com"
    )


def verify_text_post(pilot, page_token):
    scheduled_at = pilot["scheduled_at"]
    fields = "id,message,permalink_url,is_published"
    if scheduled_at is not None:
        fields += ",scheduled_publish_time"
    post = graph_get(pilot["version"], pilot["remote_id"], page_token, fields=fields)
    matches = str(post.get("id")) == pilot["remote_id"] and post.get("message") == pilot["caption"]
    if scheduled_at is not None and matches and post.get("is_published") is False:
        if post.get("scheduled_publish_time") not in (scheduled_at, str(scheduled_at)):
            raise ValueError("Meta returned a different or missing scheduled time. Check the post in Business Suite.")
        return "scheduled", None
    permalink = post.get("permalink_url")
    if not matches or post.get("is_published") is not True or not valid_facebook_permalink(permalink):
        raise ValueError("Meta accepted the post, but the caption, published state, or permalink could not be verified yet.")
    return "verified", permalink


class TextPilot:
    def __init__(self, workspace, *, scheduled=False):
        self.workspace = workspace
        self.scheduled = scheduled
        self.table = "scheduled_text_pilot" if scheduled else "text_pilot"
        with workspace.connect() as db:
            schedule_column = ", scheduled_at INTEGER NOT NULL" if scheduled else ""
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.table} (
                    id INTEGER PRIMARY KEY CHECK(id=1), draft_id INTEGER NOT NULL REFERENCES drafts(id),
                    revision INTEGER NOT NULL, caption TEXT NOT NULL, page_id TEXT NOT NULL,
                    version TEXT NOT NULL, status TEXT NOT NULL, remote_id TEXT, permalink TEXT {schedule_column}
                )
            """)

    def status(self):
        with self.workspace.connect() as db:
            row = db.execute(f"SELECT * FROM {self.table}").fetchone()
            if not row:
                return None
            state = {key: row[key] for key in ("caption", "page_id", "status", "remote_id", "permalink")}
            if self.scheduled:
                state["scheduled_local"] = datetime.fromtimestamp(row["scheduled_at"], PKT).strftime("%Y-%m-%dT%H:%M")
            return state

    def prepare(self, draft_id, caption, page_id, *, scheduled_at=None):
        if self.scheduled != (type(scheduled_at) is int):
            raise ValueError("Choose a proposed time for the scheduled test.")
        meta = self.workspace.meta.status()
        if meta["page_id"] != page_id or not meta["verified_at"]:
            raise ValueError("Verify the approved NextHaul Page first.")
        with self.workspace.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            draft = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
            if not draft or draft["caption"] != caption or draft["asset_id"] is not None:
                raise ValueError("The current draft does not match the approved text-only post.")
            existing = db.execute(f"SELECT * FROM {self.table}").fetchone()
            if existing:
                if (existing["draft_id"], existing["caption"], existing["page_id"]) != (draft_id, caption, page_id):
                    raise ValueError("A different live test is already recorded.")
                return
            values = (draft_id, draft["revision"], caption, page_id, meta["version"])
            fields = "draft_id,revision,caption,page_id,version,status"
            if self.scheduled:
                db.execute(f"INSERT INTO {self.table} ({fields},scheduled_at) VALUES (?,?,?,?,?,'ready',?)",
                           (*values, scheduled_at))
            else:
                db.execute(f"INSERT INTO {self.table} ({fields}) VALUES (?,?,?,?,?,'ready')", values)

    def run(self, data):
        token = data.get("token", "")
        if not isinstance(token, str):
            raise ValueError("Enter an Explorer user token or use the saved publishing connection.")
        token = token.strip()
        with self.workspace.connect() as db:
            pilot = db.execute(f"SELECT * FROM {self.table}").fetchone()
        if not pilot or pilot["status"] not in ("ready", "accepted", "scheduled"):
            raise ValueError("There is no live test ready to send or verify. Check the test status before continuing.")
        version, page_id = pilot["version"], pilot["page_id"]
        with self.workspace.meta.lock:
            page_token = pilot_page_token(self.workspace, version, page_id, token)
            if pilot["status"] == "ready":
                scheduled_at = self._parse_schedule(data.get("scheduled_local")) if self.scheduled else None
                self._send(pilot, page_token, scheduled_at)
            self._verify(page_token)

    @staticmethod
    def _parse_schedule(value):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", value):
            raise ValueError("Choose a date and time in Pakistan time.")
        try:
            return int(datetime.fromisoformat(value).replace(tzinfo=PKT).timestamp())
        except (ValueError, OverflowError):
            raise ValueError("Choose a valid date and time in Pakistan time.") from None

    def _send(self, pilot, page_token, scheduled_at):
        with self.workspace.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.workspace.queue.guard_legacy(db, pilot["draft_id"], self.table)
            if tuple(db.execute("SELECT paused, dry_run FROM settings").fetchone()) != (0, 0):
                raise ValueError("Unpause publishing and turn off dry-run mode for this live test.")
            draft = db.execute("SELECT revision, caption, asset_id FROM drafts WHERE id=?", (pilot["draft_id"],)).fetchone()
            if not draft or tuple(draft) != (pilot["revision"], pilot["caption"], None):
                raise ValueError("The draft changed after approval. No post was sent.")
            if self.scheduled:
                if not 600 < scheduled_at - time.time() <= 86400 * 75:
                    raise ValueError("Choose a time more than 10 minutes ahead and within 75 days.")
                changed = db.execute(
                    f"UPDATE {self.table} SET status='sending', scheduled_at=? WHERE id=1 AND status='ready'",
                    (scheduled_at,),
                ).rowcount
            else:
                changed = db.execute(
                    f"UPDATE {self.table} SET status='sending' WHERE id=1 AND status='ready'"
                ).rowcount
            if not changed:
                raise ValueError("This test was already submitted. Reload its status.")
        # The durable reservation above deliberately survives errors, crashes and ambiguous replies.
        try:
            options = {"scheduled_at": scheduled_at} if self.scheduled else {}
            response = send_text_post(pilot["version"], pilot["page_id"], page_token, pilot["caption"], **options)
        except ValueError as exc:
            raise ValueError(f"One send was attempted. Check the Page before doing anything else. {exc}") from None
        remote_id = response.get("id")
        if not isinstance(remote_id, str) or not re.fullmatch(
            rf"(?:{pilot['page_id']}_)?[0-9]{{1,30}}", remote_id
        ):
            raise ValueError("Meta returned no usable post ID. Check the Page for the result.")
        with self.workspace.connect() as db:
            db.execute(f"UPDATE {self.table} SET status='accepted', remote_id=? WHERE id=1", (remote_id,))

    def _verify(self, page_token):
        with self.workspace.connect() as db:
            pilot = db.execute(f"SELECT * FROM {self.table}").fetchone()
        if pilot["status"] == "verified":
            return
        status, permalink = verify_text_post({"scheduled_at": None, **dict(pilot)}, page_token)
        with self.workspace.connect() as db:
            db.execute(f"UPDATE {self.table} SET status=?, permalink=? WHERE id=1", (status, permalink))
