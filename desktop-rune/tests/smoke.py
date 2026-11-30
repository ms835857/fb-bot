"""Run the Rune UI against a temporary Dispatch backend with provider and browser calls mocked."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.dashboard import __main__ as backend
from src.dashboard import cleanup_review, instagram

DEFAULT_BINARY = ROOT / "desktop-rune" / "target" / "debug" / "dispatch-desktop"


class Flow:
    def __init__(self):
        self.events = []
        self.time = 0.9

    def tap(self, key, settle=0.24):
        self.events.append({"type": "tap", "t": self.time, "key": key, "hold": 0.04})
        self.time += settle
        return self

    def paste(self, key, text):
        self.tap(key, 0.17)
        self.events.append({"type": "paste", "t": self.time, "text": text})
        self.time += 0.26
        return self

    def file(self, key, path):
        self.tap(key, 0.24)
        self.events.append({"type": "file-dialog", "t": self.time, "path": str(path)})
        self.time += 0.72
        return self


def execute(binary, temporary, name, flow, *, height=2350, scene=None):
    script = temporary / f"{name}.json"
    script.write_text(json.dumps(flow.events))
    tree = temporary / f"{name}-tree.json"
    args = [str(binary), "--script", str(script), "--tree", str(tree),
            "--at", f"{flow.time + .4:.2f}", "--realtime", "--size", f"1120x{height}", "--scale", "1"]
    if scene:
        args.extend(["--scene", scene])
    result = subprocess.run(args, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise AssertionError(f"{name} Rune run failed\n{result.stderr}\n{result.stdout}")
    data = json.loads(tree.read_text())
    print(f"Ran Rune flow: {name}", flush=True)
    return data


def fake_scan(kind, _config):
    if kind == "groups":
        cards = [{"name": "Road network", "url": "https://www.facebook.com/groups/2345/"}]
    else:
        cards = [
            {"name": "Leave Alone", "url": "https://www.facebook.com/leave.alone/"},
            {"name": "Review Later", "url": "https://www.facebook.com/review.later/"},
        ]
    return cards, "test-owner", len(cards)


def fake_ai(prompt, _context):
    if "Suggest three" in prompt:
        return {"ideas": [{"topic": "Route planning basics", "angle": "Show the steps."}]}
    if "Suggest 3" in prompt:
        assert _context["instagram_trending_music"][0]["id"] == "123456"
        return {"ideas": [{"topic": "A SaaS onboarding fix", "angle": "Show one result.", "hashtags": "#SaaS #Onboarding", "audio": "Use light background music", "audio_id": "123456"}]}
    if "Instagram" in prompt:
        return {"script": "Demonstrate a real example.", "caption": "DM BUILD #SaaS", "audio": "Voiceover"}
    return {"topic": "Route planning basics", "body": "Plan the route with fuel and tolls.", "group_id": 0, "reason": ""}


def fake_meta(url, token, *, fields=None, video=None, timeout=45):
    assert token == "test-publishing-token"
    if "content_publishing_limit" in url:
        return {"data": [{"quota_usage": 0}]}
    track = {"audio_id": "123456", "title": "Test Track", "display_artist": "Test Artist"}
    if "/ig_audio?" in url:
        return {"audio": [track]}
    if "/123456?" in url:
        return track
    if url.endswith("/media_publish"):
        return {"id": "7777"}
    if url.startswith("https://rupload.facebook.com/"):
        assert video[4:8] == b"ftyp"
        return {"success": True}
    if "status_code" in url:
        return {"status_code": "FINISHED"}
    assert url.endswith("/media") and fields["upload_type"] == "resumable"
    assert json.loads(fields["audio_configuration"]) == {
        "audio_id": "123456", "audio_volume": 30, "video_volume": 100,
    }
    return {"id": "5555"}


def run(binary, directory):
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {
            "XDG_STATE_HOME": str(directory / "private"), "RUNE_CREDENTIALS": "memory",
            "GEMINI_API_KEY": "", "OPENCODE_API_KEY": "",
        }))
        db = backend.Dashboard(directory / "dispatch.sqlite3")
        startup = {"autostart": False}
        for target, name, kwargs in [
            (db, "request_completion", {"return_value": "Ready"}),
            (db, "request_json", {"side_effect": fake_ai}),
            (db, "verify_instagram", {"return_value": {"id": instagram.ACCOUNT, "username": "dev_handyman"}}),
            (db, "desktop_state", {"side_effect": lambda: {"can_configure": True, **startup}}),
            (db, "desktop_settings", {"side_effect": lambda data: startup.update(data)}),
            (db.cleanup, "keep_file", {"side_effect": lambda kind: directory / f"keep-{kind}.txt"}),
            (db.cleanup, "config", {"return_value": {}}),
            (cleanup_review, "scan_browser", {"side_effect": fake_scan}),
            (instagram, "meta", {"side_effect": fake_meta}),
        ]:
            stack.enter_context(patch.object(target, name, **kwargs))
        server = stack.enter_context(backend.ThreadingHTTPServer(("127.0.0.1", 0), backend.Handler))
        server.host = f"127.0.0.1:{server.server_port}"
        server.dashboard = db
        stack.enter_context(patch.dict(os.environ, {"DISPATCH_DESKTOP_ORIGIN": f"http://{server.host}"}))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)

        setup = Flow().tap("Settings").paste("ai-key", "test-gemini-key").tap("save-ai", .8)
        setup.tap("fb-settings-automation")
        setup.paste("fb-brief", "Use clear routing examples.").tap("save-draft-settings", .8)
        setup.tap("desktop-autostart", .7)
        setup.tap("fb-settings-connections")
        settings_tree = execute(binary, directory, "settings", setup)
        assert "Google Gemini verified" in json.dumps(settings_tree)
        assert not any(node.get("key") == "ai-key" for node in settings_tree["elements"])
        assert db.key == "test-gemini-key" and db.provider == "gemini" and startup["autostart"]
        assert "Use clear routing examples." in db.snapshot()["settings"]["brief"]

        group = Flow().tap("fb-tab-community").tap("Groups").paste("group-name", "US Dispatch Test")
        group.paste("group-url", "https://www.facebook.com/groups/4321/")
        group.paste("group-rules", "Post tips and examples only.").tap("save-group", .9)
        execute(binary, directory, "groups", group)
        assert db.snapshot()["groups"][0]["name"] == "US Dispatch Test"

        drafts = Flow().tap("fb-generate", .75).tap("fb-use-idea-0", .85)
        drafts.tap("choice-fb-destination-1").tap("choose-fb-destination-1-1")
        drafts.tap("fb-approve-1", .75).tap("fb-copy-1")
        drafts.tap("fb-reopen-1", .75).tap("choice-fb-destination-1").tap("choose-fb-destination-1-1")
        drafts.tap("fb-approve-1", .75).tap("Schedule")
        drafts.paste("fb-plan-1", "2026-12-01 23:00").tap("fb-plan-save-1", .75)
        drafts.tap("Drafts").tap("fb-pending-1", .75).tap("fb-published-1", .8)
        drafts.paste("fb-topic", "Manual review").paste("fb-body", "Manual text.").tap("fb-add", .75)
        drafts.tap("fb-skip-2", .75)
        execute(binary, directory, "drafts", drafts)
        records = {draft["id"]: draft for draft in db.snapshot()["drafts"]}
        assert records[1]["status"] == "published" and records[1]["destination"].endswith("/4321/")
        assert records[1]["planned_pkt"] == "2026-12-01 23:00"
        assert records[2]["status"] == "skipped"

        cleanup = Flow().tap("fb-tab-community").tap("Cleanup").tap("cleanup-scan", .75)
        cleanup.paste("cleanup-filter", "Leave").tap("cleanup-keep-0", .75)
        cleanup.tap("friend-timer", .75).tap("friend-timer", .75)
        cleanup.tap("cleanup-run-now").tap("cleanup-cancel")
        cleanup.tap("GroupCleanup", .75).tap("cleanup-scan", .75).tap("cleanup-keep-0", .75)
        execute(binary, directory, "cleanup", cleanup)
        assert db.cleanup.snapshot("friends")["saved_selections"] == 1
        assert db.cleanup.snapshot("groups")["saved_selections"] == 1
        assert db.friend_schedule.snapshot()["state"] == "paused"

        connect = Flow().tap("platform-instagram").tap("ig-tab-publishing")
        connect.paste("ig-token", "test-publishing-token").tap("ig-connect", .8)
        connect.tap("ig-wake", .75).tap("ig-wake", .75).tap("ig-save-schedule", .75)
        publishing_tree = execute(binary, directory, "instagram-publishing", connect)
        assert "@dev_handyman verified" in json.dumps(publishing_tree)
        assert not any(node.get("key") == "ig-token" for node in publishing_tree["elements"])

        ig = Flow().tap("platform-instagram").tap("ig-tab-ideas")
        ig.tap("ig-ideas", .75).tap("ig-write-0", .75)
        ig.file("ig-upload-1", instagram.TEST_REEL).tap("ig-pick-audio-1")
        ig.tap("ig-load-audio-1", .75).tap("ig-use-track-1-123456")
        ig.tap("ig-pick-audio-1").tap("ig-save-1", .75).tap("ig-approve-1", .75)
        ig.tap("ig-reopen-1", .75).tap("ig-approve-1", .75).tap("ig-publish-1", .85)
        ig.tap("ig-tab-leads").paste("lead-inquiry", "Founder needs onboarding help")
        ig.tap("choice-lead-source").tap("choose-lead-source-1").tap("ig-add-lead", .75)
        ig.tap("choice-lead-stage-1").tap("choose-lead-stage-1-2").tap("save-lead-1", .75)
        ig.tap("ig-tab-posts").tap("ig-sample", .8)
        execute(binary, directory, "instagram-ai", ig)
        saved = db.instagram.snapshot()
        assert saved["posts"][0]["state"] == "draft" and saved["posts"][0]["has_media"]
        assert saved["posts"][1]["published_id"] == "7777"
        assert saved["posts"][1]["audio_title"] == "Test Track · Test Artist"
        assert saved["leads"][0]["state"] == "Booked" and saved["leads"][0]["post_id"] == 1
        assert saved["connected"] and not saved["awake"]
        with urlopen(f"http://{server.host}/api/instagram/video/1", timeout=5) as response:
            assert response.read(12)[4:8] == b"ftyp"

        ai_calls = db.request_json.call_count
        manual = Flow().tap("platform-instagram").tap("ig-compose")
        manual.paste("ig-manual-topic", "A Reel written by hand").paste("ig-manual-caption", "My words. #SaaS")
        manual.tap("ig-create-manual", .75).file("ig-upload-3", instagram.TEST_REEL)
        manual.tap("choice-ig-delivery-3").tap("choose-ig-delivery-3-1").tap("ig-approve-3", .75)
        manual.paste("ig-plan-3", "2026-12-02 22:15").tap("ig-plan-save-3", .75)
        output = directory / "exported.mp4"
        manual.file("ig-export-3", output)
        manual.tap("ig-posts-schedule")
        manual_tree = execute(binary, directory, "instagram-manual", manual, height=2750)
        assert "2026-12-02 22:15 PKT" in json.dumps(manual_tree)
        assert not any(node.get("key") == "ig-publish-3" for node in manual_tree["elements"])
        assert output.read_bytes() == instagram.TEST_REEL.read_bytes()
        manual_post = db.instagram.snapshot()["posts"][0]
        assert manual_post["delivery"] == "manual" and manual_post["caption"] == "My words. #SaaS"
        assert manual_post["planned_pkt"] == "2026-12-02 22:15" and "scheduled_pkt" not in manual_post
        assert db.request_json.call_count == ai_calls
        record = Flow().tap("platform-instagram")
        record.paste("ig-link-3", "https://www.instagram.com/reel/Test123/").tap("ig-record-3", .75)
        execute(binary, directory, "instagram-record", record)
        assert db.instagram.snapshot()["posts"][0]["external_url"].endswith("/Test123/")

        reopened = backend.Dashboard(db.path)
        assert reopened.key == "test-gemini-key"
        assert reopened.instagram.snapshot()["connected"]
        assert not reopened.instagram.snapshot()["awake"]
        assert any(post["published_id"] == "7777" for post in reopened.instagram.snapshot()["posts"])
        print("Verified the native workflows, simulated publishing, and restart persistence.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_BINARY
    with tempfile.TemporaryDirectory(prefix="dispatch-rune-smoke-") as directory:
        run(binary, Path(directory))
