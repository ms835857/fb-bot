import io
import json
from unittest.mock import Mock

import pytest

from src.dashboard import next_haul_meta as meta
from src.dashboard import next_haul_reel as reel
from src.dashboard.next_haul import Workspace

PAGE = "1553502031173398"
VIDEO_ID = "123456789"
CAPTION = "Test Facebook Reel 🚛"
VIDEO = b"\0\0\0\x18ftypisom" + b"offline MP4 fixture"
APPROVAL = {"draft_id": 1, "revision": 2, "action": "publish", "confirmed": True}
CHECK = {"draft_id": 1, "revision": 2, "action": "check"}


@pytest.fixture
def reel_test(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    workspace = Workspace(tmp_path / "workspace")
    workspace.credentials.save(meta.CREDENTIAL, {"page_id": PAGE, "version": "v27.0", "verified_at": "test"})
    workspace.upload(io.BytesIO(VIDEO), len(VIDEO), "video/mp4", "coastal.mp4")
    asset, = workspace.snapshot()["assets"]
    workspace.create_draft({"title": "Facebook Reel", "caption": CAPTION, "asset_id": asset["id"]})
    workspace.draft_action(1, {"action": "approve", "revision": 1})
    monkeypatch.setattr(reel, "reel_spec", Mock(return_value="1080×1920 · 7.44s · 29.97 fps"))
    workspace.reel_pilot.prepare({"draft_id": 1, "revision": 2})
    monkeypatch.setattr(reel, "pilot_page_token", Mock(return_value="synthetic_page_token"))
    phase = Mock(side_effect=[{"video_id": VIDEO_ID}, {"success": True}])
    upload = Mock(return_value={"success": True})
    processing = {"id": VIDEO_ID, "status": {"video_status": "processing"}}
    verified = {"id": VIDEO_ID, "status": {"processing_phase": {"status": "completed"},
                "publishing_phase": {"publish_status": "published"}}}
    media = {"data": [{"id": VIDEO_ID, "description": CAPTION}]}
    read = Mock(side_effect=[processing, verified, media])
    monkeypatch.setattr(reel, "reel_phase", phase)
    monkeypatch.setattr(reel, "upload_reel", upload)
    monkeypatch.setattr(reel, "graph_get", read)
    return workspace, phase, upload, read


def test_reel_stays_processing_until_meta_confirms_on_read(reel_test):
    workspace, phase, upload, read = reel_test
    with pytest.raises(ValueError, match="permission"):
        workspace.reel_pilot.run({**APPROVAL, "confirmed": False})
    with pytest.raises(ValueError, match="Unpause"):
        workspace.reel_pilot.run(APPROVAL)
    phase.assert_not_called()
    workspace.controls({"paused": False, "dry_run": False})
    workspace.reel_pilot.run(APPROVAL)
    assert workspace.reel_pilot.status()["status"] == "processing"
    phase.assert_any_call("v27.0", PAGE, "synthetic_page_token", video_id=VIDEO_ID, caption=CAPTION)
    upload.assert_called_once_with("v27.0", VIDEO_ID, "synthetic_page_token", VIDEO)
    reopened = Workspace(workspace.root)
    reopened.controls({"paused": True, "dry_run": True})
    reopened.reel_pilot.run(CHECK)
    result = reopened.reel_pilot.status()
    assert result["status"] == "verified"
    assert result["permalink"] == "https://www.facebook.com/reel/" + VIDEO_ID
    read.assert_called_with("v27.0", f"{PAGE}/video_reels", "synthetic_page_token",
                            fields="id,description", limit=25)
    assert reopened.snapshot()["drafts"][0]["delivery_status"] == "verified"
    assert phase.call_count == 2


def test_unknown_finish_is_reconciled_without_another_write(reel_test):
    workspace, phase, upload, _ = reel_test
    workspace.controls({"paused": False, "dry_run": False})
    phase.side_effect = [{"video_id": VIDEO_ID}, ValueError("network timeout")]
    with pytest.raises(ValueError, match="timeout"):
        workspace.reel_pilot.run(APPROVAL)
    reopened = Workspace(workspace.root)
    assert reopened.reel_pilot.status()["status"] == "finishing"
    with pytest.raises(ValueError):
        reopened.reel_pilot.run(APPROVAL)
    reopened.reel_pilot.run(CHECK)
    reopened.reel_pilot.run(CHECK)
    assert reopened.reel_pilot.status()["status"] == "verified"
    assert phase.call_count == 2
    upload.assert_called_once()


def test_unknown_upload_requires_a_read_and_explicit_later_finish(reel_test):
    workspace, phase, upload, read = reel_test
    workspace.controls({"paused": False, "dry_run": False})
    upload.side_effect = ValueError("network timeout")
    with pytest.raises(ValueError, match="timeout"):
        workspace.reel_pilot.run(APPROVAL)
    with pytest.raises(ValueError):
        workspace.reel_pilot.run(APPROVAL)
    read.side_effect = [
        {"id": VIDEO_ID, "status": {"uploading_phase": {"status": "complete"}}},
        {"id": VIDEO_ID, "status": {"video_status": "processing"}},
    ]
    workspace.reel_pilot.run(CHECK)
    assert workspace.reel_pilot.status()["status"] == "uploaded"
    workspace.reel_pilot.run(APPROVAL)
    assert workspace.reel_pilot.status()["status"] == "processing"
    upload.assert_called_once()
    assert phase.call_count == 2


def test_video_changes_block_reel_before_meta_write(reel_test):
    workspace, phase, _, _ = reel_test
    workspace.controls({"paused": False, "dry_run": False})
    (workspace.media / workspace.reel_pilot.status()["asset_id"]).write_bytes(VIDEO + b"changed")
    with pytest.raises(ValueError, match="no longer matches"):
        workspace.reel_pilot.run(APPROVAL)
    phase.assert_not_called()


def test_reel_upload_uses_fixed_meta_url_and_binary_headers(monkeypatch):
    transport = Mock(return_value={"success": True})
    monkeypatch.setattr(meta, "graph_response", transport)
    meta.upload_reel("v27.0", VIDEO_ID, "synthetic_page_token", VIDEO)
    request = transport.call_args.args[0]
    assert request.full_url == f"https://rupload.facebook.com/video-upload/v27.0/{VIDEO_ID}"
    assert request.get_header("Authorization") == "OAuth synthetic_page_token"
    assert request.get_header("Offset") == "0"
    assert request.get_header("File_size") == str(len(VIDEO))
    assert request.data == VIDEO
    meta.reel_phase("v27.0", PAGE, "synthetic_page_token", video_id=VIDEO_ID, caption=CAPTION)
    request = transport.call_args.args[0]
    assert request.full_url == f"https://graph.facebook.com/v27.0/{PAGE}/video_reels"
    assert json.loads(request.data) == {"upload_phase": "finish", "video_state": "PUBLISHED",
                                        "video_id": VIDEO_ID, "description": CAPTION}


def test_reel_file_spec_requires_vertical_supported_dimensions(tmp_path, monkeypatch):
    output = """video #1: video/x-h264
      Duration: 0:00:07.440000000
      Width: 1080
      Height: 1920
      Frame rate: 30000/1001
"""
    process = Mock(return_value=Mock(stdout=output))
    monkeypatch.setattr(reel.subprocess, "run", process)
    assert reel.reel_spec(tmp_path / "clip") == "1080×1920 · 7.44s · 29.97 fps"
    process.return_value.stdout = output.replace("Height: 1920", "Height: 480")
    with pytest.raises(ValueError, match="9:16"):
        reel.reel_spec(tmp_path / "clip")
