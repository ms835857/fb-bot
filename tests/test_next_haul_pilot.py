from datetime import datetime, timedelta
from unittest.mock import Mock
from urllib.parse import parse_qs

import pytest

from src.dashboard.next_haul import Workspace
from src.dashboard import next_haul_pilot as pilot_module
from src.dashboard import next_haul_meta as meta
from src.dashboard.next_haul_meta import CREDENTIAL

PAGE = "123456789"
POST = f"{PAGE}_5"
CAPTION = "Approved test. 🚛"
TOKEN = "synthetic_user_token"
LINK = "https://www.facebook.com/123456789/posts/5"


@pytest.fixture
def test_run(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    workspace = Workspace(tmp_path / "workspace")
    workspace.credentials.save(CREDENTIAL, {"page_id": PAGE, "version": "v27.0", "verified_at": "test"})
    workspace.create_draft({"title": "Live test", "caption": CAPTION})
    workspace.pilot.prepare(1, CAPTION, PAGE)
    discover = Mock(return_value="temporary_page_token")
    monkeypatch.setattr(pilot_module, "discover_page", discover)
    monkeypatch.setattr(pilot_module, "verified_page_name", Mock(return_value="NextHaul"))
    send = Mock(return_value={"id": POST})
    monkeypatch.setattr(pilot_module, "send_text_post", send)
    read = Mock(return_value={"id": POST, "message": CAPTION, "permalink_url": LINK, "is_published": True})
    monkeypatch.setattr(pilot_module, "graph_get", read)
    return workspace, discover, send, read


def test_single_verified_publish_after_controls_and_permissions(test_run):
    workspace, discover, send, read = test_run
    with pytest.raises(ValueError, match="Unpause"):
        workspace.pilot.run({"token": TOKEN})
    send.assert_not_called()
    workspace.controls({"paused": False, "dry_run": False})
    workspace.pilot.run({"token": TOKEN})
    discover.assert_called_with("v27.0", TOKEN, PAGE, publishing=True)
    send.assert_called_once_with("v27.0", PAGE, "temporary_page_token", CAPTION)
    read.assert_called_once()
    assert workspace.pilot.status()["permalink"] == LINK
    with pytest.raises(ValueError, match="no live test"):
        workspace.pilot.run({"token": TOKEN})
    assert send.call_count == 1
    assert "token" not in workspace.credentials.read(CREDENTIAL)


def test_edited_draft_and_failed_permission_check_prevent_sending(test_run):
    workspace, discover, send, _ = test_run
    workspace.controls({"paused": False, "dry_run": False})
    discover.side_effect = ValueError("Publishing permission missing.")
    with pytest.raises(ValueError, match="permission missing"):
        workspace.pilot.run({"token": TOKEN})
    discover.side_effect = None
    workspace.draft_action(1, {"action": "save", "revision": 1, "title": "Edited", "caption": "Changed"})
    with pytest.raises(ValueError, match="changed"):
        workspace.pilot.run({"token": TOKEN})
    send.assert_not_called()


def test_ambiguous_send_cannot_repeat_after_restart(test_run):
    workspace, _, send, _ = test_run
    workspace.controls({"paused": False, "dry_run": False})
    send.side_effect = ValueError("Network timeout.")
    with pytest.raises(ValueError, match="One send was attempted"):
        workspace.pilot.run({"token": TOKEN})
    reopened = Workspace(workspace.root)
    assert reopened.pilot.status()["status"] == "sending"
    with pytest.raises(ValueError, match="no live test"):
        reopened.pilot.run({"token": TOKEN})
    assert send.call_count == 1


def test_known_post_can_be_verified_after_temporary_read_failure(test_run):
    workspace, _, send, read = test_run
    workspace.controls({"paused": False, "dry_run": False})
    read.side_effect = [ValueError("Temporary read failure."), read.return_value]
    with pytest.raises(ValueError, match="Temporary read failure"):
        workspace.pilot.run({"token": TOKEN})
    assert workspace.pilot.status()["remote_id"] == POST
    reopened = Workspace(workspace.root)
    reopened.pilot.run({"token": TOKEN})
    assert reopened.pilot.status()["status"] == "verified"
    assert send.call_count == 1


def test_native_schedule_survives_restart_and_only_sends_once(test_run):
    workspace, _, send, read = test_run
    workspace.controls({"paused": False, "dry_run": False})
    slot = (datetime.now(pilot_module.PKT) + timedelta(hours=1)).replace(second=0, microsecond=0)
    timestamp = int(slot.timestamp())
    workspace.schedule_pilot.prepare(1, CAPTION, PAGE, scheduled_at=timestamp)
    read.return_value = {"id": POST, "message": CAPTION, "is_published": False,
                         "scheduled_publish_time": timestamp}
    workspace.schedule_pilot.run({"token": TOKEN, "scheduled_local": slot.strftime("%Y-%m-%dT%H:%M")})
    send.assert_called_once_with("v27.0", PAGE, "temporary_page_token", CAPTION, scheduled_at=timestamp)
    assert workspace.schedule_pilot.status()["status"] == "scheduled"
    assert workspace.pilot.status()["status"] == "ready"
    read.return_value = {"id": POST, "message": CAPTION, "is_published": True, "permalink_url": LINK}
    reopened = Workspace(workspace.root)
    reopened.controls({"paused": True, "dry_run": True})
    reopened.schedule_pilot.run({"token": TOKEN})
    assert reopened.schedule_pilot.status()["status"] == "verified"
    assert reopened.schedule_pilot.status()["permalink"] == LINK
    assert send.call_count == 1


def test_schedule_requires_future_time_and_keeps_mismatched_meta_time_unverified(test_run):
    workspace, _, send, read = test_run
    workspace.controls({"paused": False, "dry_run": False})
    soon = datetime.now(pilot_module.PKT) + timedelta(minutes=1)
    workspace.schedule_pilot.prepare(1, CAPTION, PAGE, scheduled_at=int(soon.timestamp()))
    with pytest.raises(ValueError, match="10 minutes"):
        workspace.schedule_pilot.run({"token": TOKEN, "scheduled_local": soon.strftime("%Y-%m-%dT%H:%M")})
    send.assert_not_called()
    future = soon + timedelta(hours=1)
    read.return_value = {"id": POST, "message": CAPTION, "is_published": False, "scheduled_publish_time": 1}
    with pytest.raises(ValueError, match="different or missing"):
        workspace.schedule_pilot.run({"token": TOKEN, "scheduled_local": future.strftime("%Y-%m-%dT%H:%M")})
    assert workspace.schedule_pilot.status()["status"] == "accepted"
    assert send.call_count == 1


def test_native_schedule_sends_unpublished_post_with_unix_time(monkeypatch):
    transport = Mock(return_value={"id": POST})
    monkeypatch.setattr(meta, "graph_response", transport)
    assert meta.send_text_post("v27.0", PAGE, TOKEN, CAPTION, scheduled_at=1797516000) == {"id": POST}
    request = transport.call_args.args[0]
    assert request.get_method() == "POST"
    assert request.full_url == f"https://graph.facebook.com/v27.0/{PAGE}/feed"
    assert parse_qs(request.data.decode()) == {
        "message": [CAPTION], "published": ["false"], "scheduled_publish_time": ["1797516000"],
    }


def test_schedule_recheck_uses_saved_page_token_without_sending_again(test_run):
    workspace, discover, send, read = test_run
    slot = (datetime.now(pilot_module.PKT) + timedelta(hours=1)).replace(second=0, microsecond=0)
    timestamp = int(slot.timestamp())
    saved = Mock(return_value="stored_page_token")
    workspace.publishing.token_for = saved
    workspace.controls({"paused": False, "dry_run": False})
    workspace.schedule_pilot.prepare(1, CAPTION, PAGE, scheduled_at=timestamp)
    read.return_value = {"id": POST, "message": CAPTION, "is_published": False,
                         "scheduled_publish_time": timestamp}
    workspace.schedule_pilot.run({"scheduled_local": slot.strftime("%Y-%m-%dT%H:%M")})
    workspace.schedule_pilot.run({})
    assert saved.call_count == 2
    discover.assert_not_called()
    send.assert_called_once_with("v27.0", PAGE, "stored_page_token", CAPTION, scheduled_at=timestamp)
