"""One approved Facebook Reel with durable checkpoints between Meta steps."""

import hashlib
import os
import re
import subprocess

from .next_haul_meta import graph_get, post_caption, reel_phase, upload_reel
from .next_haul_pilot import pilot_page_token

REEL_LIMIT = 64 * 1024 * 1024
CHECKABLE = {"uploading", "finishing", "processing"}
WRITABLE = {"ready", "initialized", "uploaded"}


def reel_spec(path):
    try:
        result = subprocess.run(["gst-discoverer-1.0", "-t", "8", "-v", str(path)], check=True,
                                capture_output=True, text=True, timeout=12, env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:
        raise ValueError("Install GStreamer Discoverer to validate Reel files on this computer.") from None
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Could not read the Reel's video format.") from None
    output = result.stdout
    size = re.search(r"(?m)^\s*Width: (\d+)\s*\n\s*Height: (\d+)\s*$", output)
    length = re.search(r"(?m)^\s*Duration: (\d+):(\d+):(\d+(?:\.\d+)?)\s*$", output)
    rate = re.search(r"(?m)^\s*Frame rate: (\d+)/(\d+)\s*$", output)
    if not length or not size or not rate or not int(rate[2]) or "video/x-h264" not in output:
        raise ValueError("Use an H.264 MP4 with a readable video track.")
    width, height = map(int, size.groups())
    duration = int(length[1]) * 3600 + int(length[2]) * 60 + float(length[3])
    fps = int(rate[1]) / int(rate[2])
    if width < 540 or height < 960 or width * 16 != height * 9 or not 3 <= duration <= 90 or not 24 <= fps <= 60:
        raise ValueError("Use a 9:16 MP4 at 540×960 or higher, 3–90 seconds, and 24–60 fps.")
    return f"{width}×{height} · {duration:.2f}s · {fps:.2f} fps"


def phase_state(status, name):
    phase = status.get(name)
    return phase if isinstance(phase, dict) else {}


class ReelPilot:
    def __init__(self, workspace, queue_id=None):
        self.workspace = workspace
        self.table = "reel_pilot" if queue_id is None else "facebook_queue"
        self.row_id = 1 if queue_id is None else queue_id
        if queue_id is not None:
            return
        with workspace.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS reel_pilot (
                    id INTEGER PRIMARY KEY CHECK(id=1), draft_id INTEGER NOT NULL REFERENCES drafts(id),
                    revision INTEGER NOT NULL, caption TEXT NOT NULL, asset_id TEXT NOT NULL REFERENCES assets(id),
                    sha256 TEXT NOT NULL, spec TEXT NOT NULL, page_id TEXT NOT NULL, version TEXT NOT NULL,
                    status TEXT NOT NULL, video_id TEXT, permalink TEXT
                )
            """)

    def status(self):
        with self.workspace.connect() as db:
            row = db.execute(f"SELECT * FROM {self.table} WHERE id=?", (self.row_id,)).fetchone()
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
            raise ValueError("Choose the approved Reel draft.")
        page = self.workspace.meta.status()
        if not page["page_id"] or not page["verified_at"]:
            raise ValueError("Verify the NextHaul Page first.")
        with self.workspace.connect() as db:
            draft = self._draft(db, draft_id)
        if (not draft or draft["revision"] != revision or not draft["approved_hash"]
                or draft["mime"] != "video/mp4" or not 0 < draft["bytes"] <= REEL_LIMIT):
            raise ValueError("Approve the current draft with one MP4 up to 64 MiB.")
        spec = reel_spec(self.workspace.media / draft["asset_id"])
        with self.workspace.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._draft(db, draft_id)
            if current != draft:
                raise ValueError("The Reel draft changed while its video was being checked.")
            if db.execute("SELECT 1 FROM reel_pilot WHERE status!='ready'").fetchone():
                raise ValueError("A Reel test already started. Check its current status.")
            db.execute("""
                INSERT INTO reel_pilot(id,draft_id,revision,caption,asset_id,sha256,spec,page_id,version,status)
                VALUES(1,?,?,?,?,?,?,?,?,'ready')
                ON CONFLICT(id) DO UPDATE SET draft_id=excluded.draft_id, revision=excluded.revision,
                    caption=excluded.caption, asset_id=excluded.asset_id, sha256=excluded.sha256,
                    spec=excluded.spec, page_id=excluded.page_id, version=excluded.version
            """, (draft_id, revision, post_caption(draft), draft["asset_id"], draft["sha256"],
                  spec, page["page_id"], page["version"]))

    def run(self, data):
        token = data.get("token", "")
        if not isinstance(token, str):
            raise ValueError("Enter an Explorer user token or use the saved publishing connection.")
        action = data.get("action")
        with self.workspace.meta.lock:
            pilot = self.status()
            if not pilot or (data.get("draft_id"), data.get("revision")) != (pilot["draft_id"], pilot["revision"]):
                raise ValueError("Review the current Reel caption and video first.")
            if action == "check" and pilot["status"] in CHECKABLE:
                page_token = pilot_page_token(self.workspace, pilot["version"], pilot["page_id"], token.strip())
                return self._check(pilot, page_token)
            if action != "publish" or pilot["status"] not in WRITABLE or data.get("confirmed") is not True:
                raise ValueError("Confirm that you have permission to use the video and approve public posting.")
            page_token = pilot_page_token(self.workspace, pilot["version"], pilot["page_id"], token.strip())
            self._publish(pilot, page_token)

    def _reserve(self, pilot, state, next_state):
        with self.workspace.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.table == "reel_pilot":
                self.workspace.queue.guard_legacy(db, pilot["draft_id"], self.table)
            if tuple(db.execute("SELECT paused,dry_run FROM settings").fetchone()) != (0, 0):
                raise ValueError("Unpause publishing and turn off dry runs for the Reel test.")
            draft = self._draft(db, pilot["draft_id"])
            fields = ("revision", "asset_id", "sha256")
            if (not draft or not draft["approved_hash"] or post_caption(draft) != pilot["caption"]
                    or any(draft[key] != pilot[key] for key in fields)):
                raise ValueError("The Reel draft changed after approval.")
            with (self.workspace.media / pilot["asset_id"]).open("rb") as file:
                video = file.read(REEL_LIMIT + 1)
            if len(video) > REEL_LIMIT or hashlib.sha256(video).hexdigest() != pilot["sha256"]:
                raise ValueError("The video no longer matches the approved attachment.")
            changed = db.execute(f"""
                UPDATE {self.table} SET status=? WHERE id=? AND status=? AND draft_id=? AND revision=?
            """, (next_state, self.row_id, state, pilot["draft_id"], pilot["revision"])).rowcount
            if not changed:
                raise ValueError("The Reel status changed. Reload it before continuing.")
            return video

    def _publish(self, pilot, token):
        version, page_id = pilot["version"], pilot["page_id"]
        state, video_id = pilot["status"], pilot["video_id"]
        if state == "ready":
            self._reserve(pilot, "ready", "starting")
            reply = reel_phase(version, page_id, token)
            video_id = reply.get("video_id")
            if not isinstance(video_id, str) or not re.fullmatch(r"[0-9]{1,30}", video_id):
                raise ValueError("Meta did not return a usable Reel ID. Check the result before another attempt.")
            self._save_state("initialized", video_id=video_id)
            state = "initialized"
        if state == "initialized":
            video = self._reserve(pilot, "initialized", "uploading")
            if upload_reel(version, video_id, token, video).get("success") is not True:
                raise ValueError("Meta has not confirmed upload. Check its status before taking further action.")
            self._save_state("uploaded")
        self._reserve(pilot, "uploaded", "finishing")
        reply = reel_phase(version, page_id, token, video_id=video_id, caption=pilot["caption"])
        if reply.get("success") is not True:
            raise ValueError("Meta has not confirmed publishing. Check the Reel before taking further action.")
        self._save_state("processing")
        self._check(self.status(), token)

    def _save_state(self, state, *, video_id=None, permalink=None):
        with self.workspace.connect() as db:
            db.execute(f"""UPDATE {self.table} SET status=?, video_id=COALESCE(?,video_id),
                          permalink=COALESCE(?,permalink) WHERE id=?""", (state, video_id, permalink, self.row_id))

    def _check(self, pilot, token):
        version, video_id = pilot["version"], pilot["video_id"]
        result = graph_get(version, video_id, token, fields="status")
        status = result.get("status")
        if str(result.get("id")) != video_id or not isinstance(status, dict):
            raise ValueError("Meta did not return the Reel's status.")
        phases = [phase_state(status, name) for name in ("uploading_phase", "processing_phase", "publishing_phase")]
        if status.get("video_status") in ("error", "expired", "upload_failed") or any(
            phase.get("error") or phase.get("status") == "error" for phase in phases
        ) or phases[-1].get("publish_status") == "error":
            self._save_state("needs_review")
            raise ValueError("Meta reported a Reel error. Check Business Suite before another upload.")
        complete = {"complete", "completed"}
        if pilot["status"] == "uploading":
            if phases[0].get("status") in complete:
                self._save_state("uploaded")
            return
        if phases[1].get("status") not in complete or phases[2].get("publish_status") != "published":
            return
        listing = graph_get(version, f"{pilot['page_id']}/video_reels", token, fields="id,description", limit=25)
        videos = listing.get("data")
        if not isinstance(videos, list) or not any(
            isinstance(video, dict) and str(video.get("id")) == video_id
            and video.get("description") == pilot["caption"] for video in videos
        ):
            raise ValueError("Meta reports publication. The Reel and its caption are still unverified on NextHaul.")
        self._save_state("verified", permalink=f"https://www.facebook.com/reel/{video_id}")
