"""Isolated local editorial workspace for NextHaul's Facebook Page."""

import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
import time
from contextlib import closing, contextmanager
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event, Thread
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from .__main__ import Handler, database_lease, required_text
from .credentials import Credentials
from .next_haul_meta import PageConnection, post_caption
from .next_haul_operations import NextHaulOperations
from .next_haul_photo import PhotoPilot
from .next_haul_pilot import TextPilot
from .next_haul_publishing import PublishingConnection
from .next_haul_queue import FacebookQueue
from .next_haul_reel import ReelPilot

APP_ID = "next-haul-facebook"
APP_NAME = "NextHaul Facebook"
PORT = 8766
STATIC = Path(__file__).with_name("next_haul_web")
MAX_MEDIA = 64 * 1024 * 1024
SIGNATURES = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n", "video/mp4": b"ftyp"}


def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError(f"Use an owner-only directory for {APP_NAME}: {path}")
    return path


def data_directory():
    share = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return private_directory(share / APP_ID)


def instance_key(root):
    return hashlib.sha256(os.fsencode(root.resolve())).hexdigest()


class Workspace:
    def __init__(self, root):
        self.root = private_directory(root)
        self.path = root / "next-haul.sqlite3"
        self.media = private_directory(root / "media")
        self.credentials = Credentials(APP_ID)
        private_directory(self.credentials.directory)
        self.meta = PageConnection(self.credentials)
        self.publishing = PublishingConnection(self.meta)
        fd = os.open(self.path, os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDWR, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
                raise ValueError("The NextHaul database must be a private, independent file.")
        finally:
            os.close(fd)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    paused INTEGER NOT NULL DEFAULT 1 CHECK(paused IN (0,1)),
                    dry_run INTEGER NOT NULL DEFAULT 1 CHECK(dry_run IN (0,1))
                );
                INSERT OR IGNORE INTO settings(id) VALUES (1);
                CREATE TABLE IF NOT EXISTS assets (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, mime TEXT NOT NULL,
                    bytes INTEGER NOT NULL, sha256 TEXT NOT NULL UNIQUE, public_credit TEXT
                );
                CREATE TABLE IF NOT EXISTS drafts (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, caption TEXT NOT NULL,
                    asset_id TEXT REFERENCES assets(id), approved_hash TEXT, approved_at REAL,
                    revision INTEGER NOT NULL DEFAULT 1, planned_on TEXT
                );
                CREATE TABLE IF NOT EXISTS dry_run_audit (
                    id INTEGER PRIMARY KEY, created_at REAL NOT NULL, platform TEXT NOT NULL,
                    record_id TEXT NOT NULL, result_json TEXT NOT NULL
                );
            """)
            db.execute("BEGIN IMMEDIATE")
            if not any(row["name"] == "planned_on" for row in db.execute("PRAGMA table_info(drafts)")):
                db.execute("ALTER TABLE drafts ADD COLUMN planned_on TEXT")
            if not any(row["name"] == "public_credit" for row in db.execute("PRAGMA table_info(assets)")):
                db.execute("ALTER TABLE assets ADD COLUMN public_credit TEXT")

        self.pilot = TextPilot(self)
        self.schedule_pilot = TextPilot(self, scheduled=True)
        self.photo_pilot = PhotoPilot(self)
        self.reel_pilot = ReelPilot(self)
        self.queue = FacebookQueue(self)
        self.operations = NextHaulOperations(self)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def snapshot(self):
        with self.connect() as db:
            drafts = [dict(row) for row in db.execute("SELECT * FROM drafts ORDER BY id DESC")]
            queue = self.queue.snapshot(db)
            queued = {job["draft_id"]: job for job in queue["jobs"]}
            for draft in drafts:
                job = queued.get(draft["id"])
                draft["queue_id"] = job["id"] if job else None
                delivery = db.execute("""
                    SELECT status,permalink FROM next_haul_pilot_history WHERE draft_id=? AND status!='ready'
                      ORDER BY CASE status WHEN 'verified' THEN 1 WHEN 'scheduled' THEN 2 ELSE 3 END LIMIT 1
                """, (draft["id"],)).fetchone()
                delivery = job or delivery
                state = delivery["status"] if delivery else None
                draft["delivery_status"] = {
                    "starting": "sending", "uploading": "sending", "finishing": "sending",
                    "needs_review": "sending", "initialized": "accepted", "uploaded": "accepted",
                    "processing": "accepted", "ready": "queued",
                }.get(state, state)
                draft["delivery_permalink"] = delivery["permalink"] if delivery else None
            return {
                "drafts": drafts,
                "assets": [dict(row) for row in db.execute("SELECT * FROM assets ORDER BY rowid DESC")],
                "controls": dict(db.execute("SELECT paused,dry_run FROM settings").fetchone()),
                "meta": self.meta.status(),
                "publishing": self.publishing.status(),
                "pilot": self.pilot.status(),
                "schedule_pilot": self.schedule_pilot.status(),
                "photo_pilot": self.photo_pilot.status(),
                "reel_pilot": self.reel_pilot.status(),
                "publication_queue": queue,
                "operations": self.operations.snapshot(),
                "runs": [dict(row) for row in db.execute(
                    "SELECT record_id,created_at FROM dry_run_audit ORDER BY id DESC LIMIT 20"
                )],
            }

    def reconcile_due(self):
        if not self.publishing.status():
            return
        with self.connect() as db:
            text = db.execute("""SELECT 1 FROM scheduled_text_pilot
                                 WHERE status IN ('accepted','scheduled') AND scheduled_at<=?""",
                              (int(time.time()),)).fetchone()
        photo = self.photo_pilot.status()
        checks = []
        if text:
            checks.append((self.schedule_pilot, {}))
        if (photo and photo["status"] in ("accepted", "scheduled")
                and photo["scheduled_at"] is not None and photo["scheduled_at"] <= time.time()):
            checks.append((self.photo_pilot, {"draft_id": photo["draft_id"], "revision": photo["revision"]}))
        for pilot, data in checks:
            try:
                pilot.run(data)
            except ValueError as exc:
                logging.getLogger(__name__).warning("Scheduled post verification pending: %s", exc)
        self.queue.reconcile()

    def controls(self, data):
        if set(data) != {"paused", "dry_run"} or any(type(value) is not bool for value in data.values()):
            raise ValueError("Choose the pause and dry-run settings.")
        with self.connect() as db:
            db.execute("UPDATE settings SET paused=?,dry_run=? WHERE id=1", (data["paused"], data["dry_run"]))

    @staticmethod
    def draft_values(data):
        asset = data.get("asset_id")
        if asset is not None and (not isinstance(asset, str) or not re.fullmatch(r"[0-9a-f]{32}", asset)):
            raise ValueError("Choose a file from the media library.")
        return required_text(data, "title", 140), required_text(data, "caption", 4000), asset

    def create_draft(self, data):
        with self.connect() as db:
            db.execute("INSERT INTO drafts(title,caption,asset_id,planned_on) VALUES (?,?,?,?)",
                       (*self.draft_values(data), self.planned_date(data.get("planned_on"))))

    @staticmethod
    def planned_date(value):
        if value in (None, ""):
            return None
        if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            try:
                return date.fromisoformat(value).isoformat()
            except ValueError:
                pass
        raise ValueError("Choose a valid planned date.")

    def draft_action(self, draft_id, data):
        action = data.get("action")
        if action not in ("save", "reopen", "approve", "simulate"):
            raise ValueError("Unknown draft action.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._draft_action(db, draft_id, data)

    def approve_drafts(self, data):
        items = self.queue.batch_items(data)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for item in items:
                self._draft_action(db, item["draft_id"], {"action": "approve", "revision": item["revision"]})

    def _draft_action(self, db, draft_id, data):
        action = data["action"]
        draft = db.execute("""
            SELECT drafts.*,assets.sha256,assets.public_credit FROM drafts LEFT JOIN assets ON assets.id=drafts.asset_id
            WHERE drafts.id=?
        """, (draft_id,)).fetchone()
        if draft is None:
            raise ValueError("That draft is unavailable.")
        if data.get("revision") != draft["revision"]:
            raise ValueError("This draft has changed. Reload the workspace and review it again.")
        if action != "simulate":
            self.queue.guard_edit(db, draft_id)
        if action == "save":
            planned = self.planned_date(data.get("planned_on", draft["planned_on"]))
            db.execute("""UPDATE drafts SET title=?,caption=?,asset_id=?,planned_on=?,approved_hash=NULL,approved_at=NULL,
                          revision=revision+1
                          WHERE id=?""", (*self.draft_values(data), planned, draft_id))
            return
        if action == "reopen":
            db.execute("UPDATE drafts SET approved_hash=NULL,approved_at=NULL,revision=revision+1 WHERE id=?",
                       (draft_id,))
            return
        if draft["asset_id"]:
            with (self.media / draft["asset_id"]).open("rb") as asset:
                if hashlib.file_digest(asset, "sha256").hexdigest() != draft["sha256"]:
                    raise ValueError("The attached file changed. Attach a verified copy.")
        payload = json.dumps([APP_ID, post_caption(draft), draft["asset_id"], draft["sha256"]], ensure_ascii=False)
        snapshot = hashlib.sha256(payload.encode()).hexdigest()
        if action == "approve":
            db.execute("UPDATE drafts SET approved_hash=?,approved_at=unixepoch(),revision=revision+1 WHERE id=?",
                       (snapshot, draft_id))
            return
        if not db.execute("SELECT dry_run FROM settings").fetchone()[0]:
            raise ValueError("Enable dry-run mode to simulate this draft.")
        if draft["approved_hash"] != snapshot:
            raise ValueError("Approve the current draft before running a simulation.")
        details = json.dumps({"result": "editorial_check", "live_writes": 0})
        db.execute("INSERT INTO dry_run_audit(created_at,platform,record_id,result_json) VALUES (?,?,?,?)",
                   (time.time(), "facebook_page", str(draft_id), details))

    def upload(self, stream, length, mime, name):
        if mime not in SIGNATURES or not 12 <= length <= MAX_MEDIA:
            raise ValueError("Choose a JPEG, PNG or MP4 file up to 64 MiB.")
        destination = self.media / uuid4().hex
        file = NamedTemporaryFile(dir=self.media, delete=False)
        temp = Path(file.name)
        digest = hashlib.sha256()
        try:
            with file:
                header = stream.read(12)
                signature = header[4:8] if mime == "video/mp4" else header
                if len(header) != 12 or not signature.startswith(SIGNATURES[mime]):
                    raise ValueError("The file does not match its declared media type.")
                file.write(header)
                digest.update(header)
                remaining = length - len(header)
                while remaining:
                    chunk = stream.read(min(remaining, 65536))
                    if not chunk:
                        raise ValueError("The media upload was interrupted.")
                    file.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
            with self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT 1 FROM assets WHERE sha256=?", (digest.hexdigest(),)).fetchone():
                    return
                db.execute("INSERT INTO assets(id,name,mime,bytes,sha256) VALUES (?,?,?,?,?)",
                           (destination.name, name, mime, length, digest.hexdigest()))
                temp.rename(destination)
        except (OSError, sqlite3.Error):
            destination.unlink(missing_ok=True)
            raise
        finally:
            temp.unlink(missing_ok=True)

    def asset(self, asset_id):
        with self.connect() as db:
            return db.execute("SELECT mime,bytes FROM assets WHERE id=?", (asset_id,)).fetchone()


class WorkspaceHandler(Handler):
    def do_GET(self):
        if not self.valid_host():
            return self.reply(403, {"error": "Use the NextHaul workspace address."})
        static = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/workspace.css": ("workspace.css", "text/css; charset=utf-8"),
            "/workspace.js": ("workspace.js", "text/javascript; charset=utf-8"),
            "/route.webp": ("route.webp", "image/webp"),
        }
        try:
            if self.path == "/api/next-haul":
                return self.reply(200, self.server.workspace.snapshot())
            if self.path == "/api/next-haul/instance":
                return self.reply(200, {"instance": instance_key(self.server.workspace.root)})
            if self.path in static:
                name, mime = static[self.path]
                return self.send(200, (STATIC / name).read_bytes(), mime)
            if match := re.fullmatch(r"/api/next-haul/assets/([0-9a-f]{32})", self.path):
                asset_id = match[1]
                if asset := self.server.workspace.asset(asset_id):
                    return self.send(200, (self.server.workspace.media / asset_id).read_bytes(), asset["mime"])
        except (OSError, sqlite3.Error):
            return self.reply(500, {"error": "The NextHaul workspace file is unavailable."})
        self.reply(404, {"error": "Route not found in the NextHaul workspace."})

    def do_POST(self):
        origin = self.headers.get("Origin")
        if not self.valid_host() or (origin and origin != f"http://{self.server.host}"):
            return self.reply(403, {"error": "Use the NextHaul workspace address."})
        workspace = self.server.workspace
        url = urlsplit(self.path)
        if url.path in ("/api/next-haul/meta/text-test", "/api/next-haul/meta/schedule-test",
                        "/api/next-haul/meta/publishing", "/api/next-haul/meta/photo-test/stage",
                        "/api/next-haul/meta/photo-test", "/api/next-haul/meta/reel-test/stage",
                        "/api/next-haul/meta/reel-test", "/api/next-haul/queue/stage",
                        "/api/next-haul/queue/action", "/api/next-haul/meta/publishing-health",
                        "/api/next-haul/backup", "/api/next-haul/backup/rehearse",
                        "/api/next-haul/drafts/approve-batch", "/api/next-haul/queue/stage-batch") and origin != f"http://{self.server.host}":
            return self.reply(403, {"error": "Open publishing controls in the local NextHaul app."})
        draft = re.fullmatch(r"/api/next-haul/drafts/([1-9][0-9]{0,14})", url.path)
        routes = {
            "/api/next-haul/drafts": workspace.create_draft,
            "/api/next-haul/drafts/approve-batch": workspace.approve_drafts,
            "/api/next-haul/queue/stage-batch": workspace.queue.stage_batch,
            "/api/next-haul/controls": workspace.controls,
            "/api/next-haul/meta/connect": workspace.meta.connect,
            "/api/next-haul/meta/recheck": workspace.meta.recheck,
            "/api/next-haul/meta/publishing": workspace.publishing.connect,
            "/api/next-haul/meta/publishing-health": workspace.operations.check,
            "/api/next-haul/backup": workspace.operations.backup,
            "/api/next-haul/backup/rehearse": workspace.operations.rehearse,
            "/api/next-haul/meta/text-test": workspace.pilot.run,
            "/api/next-haul/meta/schedule-test": workspace.schedule_pilot.run,
            "/api/next-haul/meta/photo-test/stage": workspace.photo_pilot.prepare,
            "/api/next-haul/meta/photo-test": workspace.photo_pilot.run,
            "/api/next-haul/meta/reel-test/stage": workspace.reel_pilot.prepare,
            "/api/next-haul/meta/reel-test": workspace.reel_pilot.run,
            "/api/next-haul/queue/stage": workspace.queue.stage,
            "/api/next-haul/queue/action": workspace.queue.run,
        }
        try:
            self.connection.settimeout(20)
            length = int(self.headers.get("Content-Length", "0"))
            if url.path == "/api/next-haul/assets":
                name = parse_qs(url.query).get("name", [""])[0]
                workspace.upload(self.rfile, length, self.headers.get_content_type(),
                                 required_text({"name": name}, "name", 255))
            elif draft or url.path in routes:
                if self.headers.get_content_type() != "application/json" or not 0 < length <= 32768:
                    raise ValueError("Send a JSON object for this action.")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError("Send a JSON object for this action.")
                if draft:
                    workspace.draft_action(int(draft[1]), data)
                else:
                    routes[url.path](data)
            else:
                return self.reply(404, {"error": "Route not found in the NextHaul workspace."})
        except sqlite3.IntegrityError:
            return self.reply(400, {"error": "Choose an available media file."})
        except ValueError as exc:
            return self.reply(400, {"error": str(exc)})
        except (OSError, sqlite3.Error):
            return self.reply(500, {"error": "The NextHaul workspace could not save this change."})
        self.reply(200, {"ok": True})


def make_server(workspace, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), WorkspaceHandler)
    server.host = f"127.0.0.1:{server.server_port}"
    server.workspace = workspace
    return server


def serve():
    root = data_directory()
    with database_lease(root / "next-haul.sqlite3"), make_server(Workspace(root), PORT) as server:
        stopped = Event()

        def reconcile():
            while not stopped.is_set():
                try:
                    server.workspace.operations.check(automatic=True)
                    server.workspace.reconcile_due()
                except (OSError, sqlite3.Error):
                    logging.getLogger(__name__).warning("Could not read the scheduled post verification state.")
                stopped.wait(300)

        worker = Thread(target=reconcile, daemon=True)
        worker.start()
        print(f"{APP_NAME} · http://{server.host}", flush=True)
        try:
            server.serve_forever()
        finally:
            stopped.set()
