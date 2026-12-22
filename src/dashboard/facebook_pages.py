"""Facebook Page publishing through Meta's documented Page Feed endpoint."""

import re
import threading
import time
from urllib.parse import urlencode

from . import approvals
from .instagram import GRAPH, meta, text

PERMISSIONS = {"pages_manage_posts", "pages_read_engagement", "pages_show_list"}
CONTENT_TASKS = {"CREATE_CONTENT", "PROFILE_PLUS_CREATE_CONTENT", "MANAGE", "PROFILE_PLUS_MANAGE"}


class FacebookPages:
    def __init__(self, dashboard):
        self.dashboard = dashboard
        self.connection = dashboard.credentials.read("facebook-page")
        self.lock = threading.Lock()
        with dashboard.connect() as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(drafts)")}
            for column in ("page_id", "page_post_id"):
                if column not in columns:
                    db.execute(f"ALTER TABLE drafts ADD COLUMN {column} TEXT")
            if "schedule_attempt" not in columns:
                db.execute("ALTER TABLE drafts ADD COLUMN schedule_attempt INTEGER")
            db.execute("UPDATE drafts SET status='page_check' WHERE status='page_sending'")

    def destination(self):
        return {key: self.connection[key] for key in ("id", "name") if key in self.connection}

    def connect(self, data):
        token = text(data, "token", 4096)
        page_id = text(data, "page_id", 30)
        if not re.fullmatch(r"[!-~]+", token) or not re.fullmatch(r"[0-9]+", page_id):
            raise ValueError("Enter a numeric Page ID and the Facebook user access token.")
        permissions = meta(f"{GRAPH}/me/permissions", token, timeout=12)
        granted = {item.get("permission") for item in permissions.get("data", []) if item.get("status") == "granted"}
        if not PERMISSIONS <= granted:
            raise ValueError("Grant pages_manage_posts, pages_read_engagement and pages_show_list to this Facebook token.")
        query = {"fields": "id,name,tasks,access_token", "limit": 100}
        while True:
            result = meta(f"{GRAPH}/me/accounts?{urlencode(query)}", token, timeout=12)
            page = next((item for item in result.get("data", []) if str(item.get("id")) == page_id), None)
            if page:
                break
            paging = result.get("paging", {})
            cursor = paging.get("cursors", {}).get("after")
            if not paging.get("next") or not cursor or cursor == query.get("after"):
                raise ValueError("Meta did not list this Page among the accounts you manage.")
            query["after"] = cursor
        if not CONTENT_TASKS.intersection(page.get("tasks") or []) or not page.get("access_token") or not page.get("name"):
            raise ValueError("Meta did not grant content access to this Facebook Page.")
        connection = {"id": page_id, "name": page["name"], "token": page["access_token"]}
        with self.lock:
            self.dashboard.credentials.save("facebook-page", connection)
            self.connection = connection

    def publish(self, draft_id, schedule):
        with self.lock:
            connection = self.connection
            if not connection:
                raise ValueError("Connect a Facebook Page under Settings before publishing.")
            with self.dashboard.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                draft = db.execute("SELECT * FROM drafts WHERE id=? AND status='approved' AND page_id=?",
                                   (draft_id, connection["id"])).fetchone()
                if not draft:
                    raise ValueError("Approve this post for the connected Page first.")
                try:
                    approvals.gate(db, draft)
                except approvals.ApprovalMismatch:
                    db.execute("UPDATE drafts SET status='review' WHERE id=?", (draft_id,))
                    db.commit()
                    raise
                fields = {"message": draft["body"]}
                if schedule:
                    timestamp = draft["planned_at"]
                    # Allow enough time for the request to reach Meta.
                    if timestamp is None or not 600 <= int(timestamp) - int(time.time()) <= 30 * 86400:
                        raise ValueError("Save a PKT time between 10 minutes and 30 days from now.")
                    fields.update(published="false", scheduled_publish_time=int(timestamp))
                if db.execute("SELECT dry_run_mode FROM settings").fetchone()[0]:
                    from .journal import dry_run
                    dry_run(db, "facebook_page", draft_id, {"result":"ready", "scheduled":schedule})
                    return {"dry_run":True}
                db.execute("UPDATE drafts SET status='page_sending',schedule_attempt=? WHERE id=?", (int(schedule), draft_id))
            try:
                reply = meta(f"{GRAPH}/{connection['id']}/feed", connection["token"], fields=fields, timeout=20)
                post_id = str(reply.get("id", ""))
                if not re.fullmatch(r"[0-9]+(?:_[0-9]+)?", post_id):
                    raise ValueError("Meta did not return a Page post ID.")
            except ValueError:
                with self.dashboard.connect() as db:
                    db.execute("UPDATE drafts SET status='page_check' WHERE id=?", (draft_id,))
                raise ValueError("Dispatch could not confirm the result. Check the Page or Meta Business Suite before submitting the post again.") from None

            status = "page_scheduled" if schedule else "published"
            with self.dashboard.connect() as db:
                if not schedule:
                    from .journal import record
                    record(db, platform="facebook_page", mode="API_SANCTIONED", destination=connection["id"],
                           url=f"https://www.facebook.com/{post_id.split('_')[-1]}", published_at=time.time(),
                           caption=draft["body"], source=f"page:{draft_id}")
                db.execute("UPDATE drafts SET status=?, page_post_id=?, post_url=? WHERE id=?",
                           (status, post_id, f"https://www.facebook.com/{post_id.split('_')[-1]}" if not schedule else None,
                            draft_id))

    def refresh(self, draft_id):
        with self.lock, self.dashboard.connect() as db:
            page = self.connection
            draft = db.execute("SELECT page_post_id FROM drafts WHERE id=? AND page_id=? AND status='page_scheduled'",
                               (draft_id, page.get("id"))).fetchone()
            if not draft:
                raise ValueError("Choose a scheduled post for the connected Page.")
            post_id = draft["page_post_id"]
            post = meta(f"{GRAPH}/{post_id}?fields=is_published", page["token"], timeout=12)
            if post.get("is_published") is True:
                url = f"https://www.facebook.com/{post_id.split('_')[-1]}"
                from .journal import record
                row = db.execute("SELECT body,page_id FROM drafts WHERE id=?", (draft_id,)).fetchone()
                record(db, platform="facebook_page", mode="API_SANCTIONED", destination=row["page_id"],
                       url=url, published_at=None, caption=row["body"], source=f"page:{draft_id}")
                db.execute("UPDATE drafts SET status='published', post_url=? WHERE id=?", (url, draft_id))

    def reconcile(self, draft_id, confirmed=None):
        with self.lock, self.dashboard.connect() as db:
            page = self.connection
            draft = db.execute("SELECT * FROM drafts WHERE id=? AND page_id=? AND status='page_check' "
                               "AND schedule_attempt=1", (draft_id, page.get("id"))).fetchone()
            if not draft:
                raise ValueError("Select an unresolved scheduled post for the connected Page.")
            query = {"fields": "id,message,scheduled_publish_time", "limit": 100}
            candidates = []
            seen = set()
            while True:
                result = meta(f"{GRAPH}/{page['id']}/scheduled_posts?{urlencode(query)}", page["token"], timeout=12)
                for item in result.get("data", []):
                    remote = str(item.get("id", ""))
                    if (item.get("message") == draft["body"] and
                        str(item.get("scheduled_publish_time")) == str(int(draft["planned_at"])) and
                        re.fullmatch(r"[0-9]+(?:_[0-9]+)?", remote)):
                        candidates.append(remote)
                paging = result.get("paging", {})
                cursor = paging.get("cursors", {}).get("after")
                if not paging.get("next") or not cursor or cursor in seen:
                    break
                seen.add(cursor)
                query["after"] = cursor
            if confirmed is not None:
                if confirmed not in candidates:
                    raise ValueError("Choose a matching scheduled Page post.")
                db.execute("UPDATE drafts SET status='page_scheduled',page_post_id=? WHERE id=? AND status='page_check'",
                           (confirmed, draft_id))
            return {"candidates": candidates}
