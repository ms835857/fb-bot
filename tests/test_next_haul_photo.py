import io
from email import policy
from email.parser import BytesParser
from unittest.mock import Mock

import pytest

from src.dashboard import next_haul_meta as meta
from src.dashboard import next_haul_photo as photo
from src.dashboard.next_haul import Workspace

PAGE = "123456789"
PHOTO = "123456700"
POST = PAGE + "_555"
CAPTION = "Roadside photo test. 🚛"
IMAGE = b"\x89PNG\r\n\x1a\n" + b"offline fixture"
LINK = f"https://www.facebook.com/{PAGE}/posts/555"


@pytest.fixture
def photo_test(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    workspace = Workspace(tmp_path / "workspace")
    workspace.credentials.save(meta.CREDENTIAL, {"page_id": PAGE, "version": "v27.0", "verified_at": "test"})
    workspace.upload(io.BytesIO(IMAGE), len(IMAGE), "image/png", "road.png")
    asset, = workspace.snapshot()["assets"]
    workspace.create_draft({"title": "Photo", "caption": CAPTION, "asset_id": asset["id"]})
    workspace.draft_action(1, {"action": "approve", "revision": 1})
    workspace.photo_pilot.prepare({"draft_id": 1, "revision": 2})
    monkeypatch.setattr(photo, "pilot_page_token", Mock(return_value="stored_page_token"))
    send = Mock(return_value={"id": PHOTO, "post_id": POST})
    read = Mock(side_effect=[
        {"id": PHOTO, "name": CAPTION, "from": {"id": PAGE}, "page_story_id": POST},
        {"id": POST, "is_published": True, "permalink_url": LINK},
    ])
    monkeypatch.setattr(photo, "send_photo_post", send)
    monkeypatch.setattr(photo, "graph_get", read)
    return workspace, send, read


def approve_and_send(workspace):
    workspace.photo_pilot.run({"draft_id": 1, "revision": 2, "confirmed": True})


def test_photo_requires_confirmation_and_publishing_controls(photo_test):
    workspace, send, _ = photo_test
    with pytest.raises(ValueError, match="Confirm the image rights"):
        workspace.photo_pilot.run({"draft_id": 1, "revision": 2})
    with pytest.raises(ValueError, match="Unpause"):
        approve_and_send(workspace)
    send.assert_not_called()
    workspace.controls({"paused": False, "dry_run": False})
    approve_and_send(workspace)
    send.assert_called_once_with("v27.0", PAGE, "stored_page_token", CAPTION, "image/png", IMAGE)
    result = workspace.photo_pilot.status()
    assert (result["status"], result["photo_id"], result["post_id"], result["permalink"]) == ("verified", PHOTO, POST, LINK)
    with pytest.raises(ValueError, match="no photo test"):
        approve_and_send(workspace)


@pytest.mark.parametrize("change", ["caption", "bytes"])
def test_snapshot_blocks_changed_content(photo_test, change):
    workspace, send, _ = photo_test
    workspace.controls({"paused": False, "dry_run": False})
    if change == "caption":
        workspace.draft_action(1, {"action": "save", "revision": 2, "title": "Edited", "caption": "Changed"})
    else:
        (workspace.media / workspace.photo_pilot.status()["asset_id"]).write_bytes(IMAGE + b"changed")
    with pytest.raises(ValueError, match="changed|no longer"):
        approve_and_send(workspace)
    assert workspace.photo_pilot.status()["status"] == "ready"
    send.assert_not_called()


def test_known_photo_can_be_verified_after_restart_without_resend(photo_test):
    workspace, send, read = photo_test
    workspace.controls({"paused": False, "dry_run": False})
    send.return_value = {"id": PHOTO}
    read.side_effect = [
        ValueError("Meta temporarily unavailable"),
        {"id": PHOTO, "name": CAPTION, "from": {"id": PAGE}, "page_story_id": POST},
        {"id": POST, "is_published": True, "permalink_url": LINK},
    ]
    with pytest.raises(ValueError, match="temporarily"):
        approve_and_send(workspace)
    assert workspace.photo_pilot.status()["photo_id"] == PHOTO
    reopened = Workspace(workspace.root)
    reopened.controls({"paused": True, "dry_run": True})
    reopened.photo_pilot.run({"draft_id": 1, "revision": 2})
    assert reopened.photo_pilot.status()["status"] == "verified"
    send.assert_called_once()


def test_ambiguous_photo_upload_cannot_repeat(photo_test):
    workspace, send, _ = photo_test
    workspace.controls({"paused": False, "dry_run": False})
    send.side_effect = ValueError("timeout")
    with pytest.raises(ValueError, match="upload was attempted"):
        approve_and_send(workspace)
    assert workspace.photo_pilot.status()["status"] == "sending"
    with pytest.raises(ValueError, match="no photo test"):
        approve_and_send(Workspace(workspace.root))
    send.assert_called_once()


def test_official_photo_multipart_request_uses_private_image_bytes(monkeypatch):
    transport = Mock(return_value={"id": PHOTO})
    monkeypatch.setattr(meta, "graph_response", transport)
    assert meta.send_photo_post("v27.0", PAGE, "synthetic_page_token", CAPTION, "image/png", IMAGE) == {"id": PHOTO}
    request = transport.call_args.args[0]
    assert request.get_method() == "POST"
    assert request.full_url == f"https://graph.facebook.com/v27.0/{PAGE}/photos"
    headers = f"Content-Type: {request.get_header('Content-type')}\r\n\r\n".encode()
    message = BytesParser(policy=policy.default).parsebytes(headers + request.data)
    parts = {part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
             for part in message.iter_parts()}
    assert parts == {"source": IMAGE, "caption": CAPTION.encode(), "published": b"true"}


def test_photo_schedule_is_sent_once_and_later_verified(photo_test, monkeypatch):
    import time

    workspace, send, read = photo_test
    workspace.controls({"paused": False, "dry_run": False})
    scheduled_at = int(time.time()) + 3600
    read.side_effect = [
        {"id": POST, "message": CAPTION, "is_published": False, "scheduled_publish_time": scheduled_at},
        {"id": POST, "message": CAPTION, "is_published": True, "permalink_url": LINK},
    ]
    workspace.photo_pilot.run({"draft_id": 1, "revision": 2, "confirmed": True, "scheduled_at": scheduled_at})
    send.assert_called_once_with("v27.0", PAGE, "stored_page_token", CAPTION, "image/png", IMAGE,
                                 scheduled_at=scheduled_at)
    assert workspace.snapshot()["drafts"][0]["delivery_status"] == "scheduled"
    monkeypatch.setattr(photo.time, "time", lambda: scheduled_at + 1)
    Workspace(workspace.root).photo_pilot.run({"draft_id": 1, "revision": 2})
    assert workspace.snapshot()["drafts"][0]["delivery_status"] == "verified"
    assert workspace.snapshot()["drafts"][0]["delivery_permalink"] == LINK
    send.assert_called_once()


def test_scheduled_photo_multipart_disables_immediate_publication(monkeypatch):
    transport = Mock(return_value={"id": PHOTO})
    monkeypatch.setattr(meta, "graph_response", transport)
    meta.send_photo_post("v27.0", PAGE, "synthetic_page_token", CAPTION, "image/png", IMAGE, scheduled_at=1234567890)
    request = transport.call_args.args[0]
    headers = f"Content-Type: {request.get_header('Content-type')}\r\n\r\n".encode()
    message = BytesParser(policy=policy.default).parsebytes(headers + request.data)
    parts = {part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
             for part in message.iter_parts()}
    assert parts == {"source": IMAGE, "caption": CAPTION.encode(), "published": b"false",
                     "scheduled_publish_time": b"1234567890", "unpublished_content_type": b"SCHEDULED"}
