"""Single-photo pilot for a locally approved NextHaul Page draft."""

import hashlib
import re
import time

from .next_haul_meta import PHOTO_EXTENSIONS, PHOTO_LIMIT, graph_get, post_caption, send_photo_post
from .next_haul_pilot import pilot_page_token, valid_facebook_permalink


class PhotoPilot:
    def __init__(self, workspace, queue_id=None):
        self.workspace = workspace
        self.table = "photo_pilot" if queue_id is None else "facebook_queue"
        self.row_id = 1 if queue_id is None else queue_id
        if queue_id is not None:
            return
        with workspace.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS photo_pilot (
                    id INTEGER PRIMARY KEY CHECK(id=1), draft_id INTEGER NOT NULL REFERENCES drafts(id),
                    revision INTEGER NOT NULL, caption TEXT NOT NULL, asset_id TEXT NOT NULL REFERENCES assets(id),
                    sha256 TEXT NOT NULL, page_id TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL,
                    photo_id TEXT, post_id TEXT, permalink TEXT
                )
            """)
            if not any(row["name"] == "scheduled_at" for row in db.execute("PRAGMA table_info(photo_pilot)")):
                db.execute("ALTER TABLE photo_pilot ADD COLUMN scheduled_at INTEGER")

    def status(self):
        with self.workspace.connect() as db:
            row = db.execute("SELECT * FROM photo_pilot WHERE id=1").fetchone()
            return dict(row) if row else None

    @staticmethod
    def _draft(db, draft_id):
        return db.execute("""
            SELECT drafts.*, assets.sha256, assets.mime, assets.bytes, assets.public_credit FROM drafts
            JOIN assets ON assets.id=drafts.asset_id WHERE drafts.id=?
        """, (draft_id,)).fetchone()

    def prepare(self, data):
        draft_id, revision = data.get("draft_id"), data.get("revision")
        if type(draft_id) is not int or not 1 <= draft_id < 10**15 or type(revision) is not int:
            raise ValueError("Choose the approved photo draft.")
        with self.workspace.meta.lock, self.workspace.connect() as db:
            page = self.workspace.meta.status()
            if not page["page_id"] or not page["verified_at"]:
                raise ValueError("Verify the NextHaul Page first.")
            db.execute("BEGIN IMMEDIATE")
            draft = self._draft(db, draft_id)
            if (not draft or draft["revision"] != revision or not draft["approved_hash"]
                    or draft["mime"] not in PHOTO_EXTENSIONS or not 0 < draft["bytes"] <= PHOTO_LIMIT):
                raise ValueError("Approve the current draft with one JPEG or PNG up to 10 MB.")
            if db.execute("SELECT 1 FROM photo_pilot WHERE status!='ready'").fetchone():
                raise ValueError("A photo test was already attempted. Check its recorded status.")
            db.execute("""
                INSERT INTO photo_pilot(id,draft_id,revision,caption,asset_id,sha256,page_id,version,status)
                VALUES(1,?,?,?,?,?,?,?,'ready')
                ON CONFLICT(id) DO UPDATE SET draft_id=excluded.draft_id, revision=excluded.revision,
                    caption=excluded.caption, asset_id=excluded.asset_id, sha256=excluded.sha256,
                    page_id=excluded.page_id, version=excluded.version
            """, (draft_id, revision, post_caption(draft), draft["asset_id"], draft["sha256"],
                  page["page_id"], page["version"]))

    def run(self, data):
        token = data.get("token", "")
        if not isinstance(token, str):
            raise ValueError("Enter an Explorer user token or use the saved publishing connection.")
        with self.workspace.meta.lock:
            pilot = self.status()
            if not pilot or pilot["status"] not in ("ready", "accepted", "scheduled"):
                raise ValueError("There is no photo test ready to send or verify.")
            if (data.get("draft_id"), data.get("revision")) != (pilot["draft_id"], pilot["revision"]):
                raise ValueError("The photo test changed. Review the current caption and image again.")
            if pilot["status"] == "ready" and data.get("confirmed") is not True:
                raise ValueError("Confirm the image rights and approve the photo post on NextHaul.")
            page_token = pilot_page_token(self.workspace, pilot["version"], pilot["page_id"], token.strip())
            if pilot["status"] == "ready":
                self._send(pilot, page_token, data.get("scheduled_at"))
            self._verify(self.status(), page_token)

    def _send(self, pilot, page_token, scheduled_at):
        if scheduled_at is not None and (type(scheduled_at) is not int or not 600 < scheduled_at - time.time() <= 75 * 86400):
            raise ValueError("Choose a schedule more than 10 minutes ahead and within 75 days.")
        with self.workspace.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.workspace.queue.guard_legacy(db, pilot["draft_id"], "photo_pilot")
            if tuple(db.execute("SELECT paused,dry_run FROM settings").fetchone()) != (0, 0):
                raise ValueError("Unpause publishing and turn off dry runs for the photo test.")
            draft = self._draft(db, pilot["draft_id"])
            fields = ("revision", "asset_id", "sha256")
            if (not draft or not draft["approved_hash"] or post_caption(draft) != pilot["caption"]
                    or any(draft[key] != pilot[key] for key in fields)):
                raise ValueError("The draft changed after approval. Reapprove it and stage it again.")
            mime = draft["mime"]
            with (self.workspace.media / pilot["asset_id"]).open("rb") as file:
                image = file.read(PHOTO_LIMIT + 1)
            if (mime not in PHOTO_EXTENSIONS or len(image) > PHOTO_LIMIT
                    or hashlib.sha256(image).hexdigest() != pilot["sha256"]):
                raise ValueError("The image no longer matches the approved attachment.")
            if not db.execute("UPDATE photo_pilot SET status='sending', scheduled_at=? WHERE id=1 AND status='ready'",
                              (scheduled_at,)).rowcount:
                raise ValueError("This photo test was already submitted.")
        try:
            options = {"scheduled_at": scheduled_at} if scheduled_at is not None else {}
            response = send_photo_post(pilot["version"], pilot["page_id"], page_token, pilot["caption"], mime, image, **options)
        except ValueError as exc:
            raise ValueError(f"An upload was attempted. Check the Page for the result before trying anything else. {exc}") from None
        photo_id = response.get("id")
        if not isinstance(photo_id, str) or not re.fullmatch(r"[0-9]{1,30}", photo_id):
            raise ValueError("Meta returned no usable photo ID. Check the Page before taking further action.")
        post_id = self._post_id(response.get("post_id"), pilot["page_id"])
        with self.workspace.connect() as db:
            db.execute("UPDATE photo_pilot SET status='accepted', photo_id=?, post_id=? WHERE id=1",
                       (photo_id, post_id))

    @staticmethod
    def _post_id(value, page_id):
        if isinstance(value, str) and re.fullmatch(rf"(?:{page_id}_)?[0-9]{{1,30}}", value):
            return value
        return None

    def _verify(self, pilot, token):
        if pilot["scheduled_at"] is not None:
            return self._verify_scheduled(pilot, token)
        version, page_id = pilot["version"], pilot["page_id"]
        photo = graph_get(version, pilot["photo_id"], token, fields="id,name,from{id},page_story_id")
        actor = photo.get("from")
        if (str(photo.get("id")) != pilot["photo_id"] or photo.get("name") != pilot["caption"]
                or not isinstance(actor, dict) or str(actor.get("id")) != page_id):
            raise ValueError("Meta accepted the upload. The photo's caption or Page is still unverified.")
        story = self._post_id(photo.get("page_story_id"), page_id)
        post_id = pilot["post_id"] or story
        if not post_id or (story and story.rsplit("_", 1)[-1] != post_id.rsplit("_", 1)[-1]):
            raise ValueError("Meta accepted the upload. Its matching Page post is still unverified.")
        with self.workspace.connect() as db:
            db.execute(f"UPDATE {self.table} SET post_id=? WHERE id=?", (post_id, self.row_id))
        post = graph_get(version, post_id, token, fields="id,is_published,permalink_url")
        permalink = post.get("permalink_url")
        if (str(post.get("id")) != post_id or post.get("is_published") is not True
                or not valid_facebook_permalink(permalink)):
            raise ValueError("Meta accepted the upload. Its published state or Facebook link is still unverified.")
        with self.workspace.connect() as db:
            db.execute(f"UPDATE {self.table} SET status='verified', permalink=? WHERE id=?", (permalink, self.row_id))

    def _verify_scheduled(self, pilot, token):
        version, page_id, scheduled_at = pilot["version"], pilot["page_id"], pilot["scheduled_at"]
        post_id = pilot["post_id"]
        if not post_id:
            # Only bind a scheduled post to the uploaded photo's exact ID.
            listing = graph_get(version, f"{page_id}/scheduled_posts", token,
                                fields="id,message,scheduled_publish_time,attachments{target{id}}", limit=100)
            matches = []
            posts = listing.get("data")
            for post in posts if isinstance(posts, list) else []:
                if (not isinstance(post, dict) or post.get("message") != pilot["caption"]
                        or post.get("scheduled_publish_time") not in (scheduled_at, str(scheduled_at))):
                    continue
                attachments = post.get("attachments")
                entries = attachments.get("data", []) if isinstance(attachments, dict) else []
                for item in entries if isinstance(entries, list) else []:
                    target = item.get("target") if isinstance(item, dict) else None
                    if isinstance(target, dict) and str(target.get("id")) == pilot["photo_id"]:
                        matches.append(self._post_id(post.get("id"), page_id))
                        break
            if len(matches) != 1 or not matches[0]:
                raise ValueError("Meta returned a photo ID, but the exact scheduled post could not be confirmed.")
            post_id = matches[0]
            with self.workspace.connect() as db:
                db.execute(f"UPDATE {self.table} SET post_id=? WHERE id=?", (post_id, self.row_id))
        post = graph_get(version, post_id, token, fields="id,message,scheduled_publish_time,is_published,permalink_url")
        if str(post.get("id")) != post_id or post.get("message") != pilot["caption"]:
            raise ValueError("Meta has not confirmed the matching photo post and caption.")
        if post.get("is_published") is False:
            if post.get("scheduled_publish_time") not in (scheduled_at, str(scheduled_at)):
                raise ValueError("Meta has not confirmed the requested photo post time.")
            with self.workspace.connect() as db:
                db.execute(f"UPDATE {self.table} SET status='scheduled' WHERE id=?", (self.row_id,))
            return
        permalink = post.get("permalink_url")
        if post.get("is_published") is not True or not valid_facebook_permalink(permalink):
            raise ValueError("The scheduled photo post is not yet verified as published.")
        if time.time() < scheduled_at:
            raise ValueError("Meta reports the photo is already published before the approved time. Check the Page.")
        with self.workspace.connect() as db:
            db.execute(f"UPDATE {self.table} SET status='verified', permalink=? WHERE id=?", (permalink, self.row_id))
