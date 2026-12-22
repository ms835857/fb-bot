import io
from types import SimpleNamespace

import pytest

from src.dashboard.__main__ import Dashboard
from src.dashboard.next_haul import Workspace, WorkspaceHandler
from src.next_haul import install


@pytest.fixture
def workspaces(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    dispatch = Dashboard(tmp_path / "dispatch" / "dispatch.sqlite3")
    return dispatch, Workspace(tmp_path / "next-haul")


def test_state_credentials_media_and_controls_are_isolated(workspaces):
    dispatch, facebook = workspaces
    dispatch.credentials.save("facebook-page", {"token": "other-workspace-fixture"})
    dispatch.credentials.save("instagram", {"token": "instagram-fixture"})
    (dispatch.instagram.media).mkdir()
    (dispatch.instagram.media / "existing.mp4").write_bytes(b"existing reel")
    dispatch.add_draft({"topic": "Existing draft", "body": "Leave it in Dispatch"})
    with dispatch.connect() as db:
        dispatch_settings = [tuple(row) for row in db.execute("SELECT * FROM settings ORDER BY rowid")]
    assert facebook.credentials.read("facebook-page") == {}
    assert facebook.credentials.read("instagram") == {}
    assert facebook.snapshot()["drafts"] == []
    assert list(facebook.media.iterdir()) == []
    assert facebook.snapshot()["controls"] == {"dry_run": 1, "paused": 1}

    facebook.credentials.save("facebook-page", {"token": "next-haul-fixture"})
    facebook.controls({"paused": False, "dry_run": False})
    facebook.create_draft({"title": "NextHaul draft", "caption": "NextHaul caption"})
    assert dispatch.credentials.read("facebook-page") == {"token": "other-workspace-fixture"}
    assert dispatch.credentials.read("instagram") == {"token": "instagram-fixture"}
    assert (dispatch.instagram.media / "existing.mp4").read_bytes() == b"existing reel"
    with dispatch.connect() as db:
        assert [tuple(row) for row in db.execute("SELECT * FROM settings ORDER BY rowid")] == dispatch_settings
        assert [row["topic"] for row in db.execute("SELECT topic FROM drafts")] == ["Existing draft"]
    with facebook.connect() as db:
        assert db.execute("SELECT 1 FROM sqlite_schema WHERE name LIKE 'ig_%'").fetchone() is None


def test_assets_approvals_and_dry_run_survive_restart(workspaces):
    _, facebook = workspaces
    photo = b"\x89PNG\r\n\x1a\n" + b"fixture"
    with pytest.raises(ValueError, match="declared media type"):
        facebook.upload(io.BytesIO(photo), len(photo), "video/mp4", "wrong.mp4")
    facebook.upload(io.BytesIO(photo), len(photo), "image/png", "truck.png")
    facebook.upload(io.BytesIO(photo), len(photo), "image/png", "duplicate.png")
    asset, = facebook.snapshot()["assets"]
    facebook.create_draft({"title": "Post", "caption": "Owner operators", "asset_id": asset["id"]})
    with pytest.raises(ValueError, match="Approve"):
        facebook.draft_action(1, {"action": "simulate", "revision": 1})
    facebook.draft_action(1, {"action": "approve", "revision": 1})
    reloaded = Workspace(facebook.root)
    reloaded.draft_action(1, {"action": "simulate", "revision": 2})
    assert len(reloaded.snapshot()["runs"]) == 1
    reloaded.draft_action(1, {"action": "save", "revision": 2, "title": "Edited", "caption": "New"})
    assert reloaded.snapshot()["drafts"][0]["approved_hash"] is None
    with pytest.raises(ValueError, match="changed"):
        reloaded.draft_action(1, {"action": "approve", "revision": 2})
    assert len(reloaded.snapshot()["runs"]) == 1


def test_planned_date_migration_preserves_drafts_and_is_editorial_only(workspaces):
    _, workspace = workspaces
    workspace.create_draft({"title": "Legacy draft", "caption": "Legacy caption"})
    with workspace.connect() as db:
        db.execute("ALTER TABLE drafts DROP COLUMN planned_on")

    reopened = Workspace(workspace.root)
    draft, = reopened.snapshot()["drafts"]
    assert (draft["caption"], draft["planned_on"], draft["revision"]) == ("Legacy caption", None, 1)
    data = {"action": "save", "revision": 1, "title": draft["title"], "caption": draft["caption"]}
    with pytest.raises(ValueError, match="planned date"):
        reopened.draft_action(1, {**data, "planned_on": "2027-02-30"})
    reopened.draft_action(1, {**data, "planned_on": "2027-01-04"})
    reopened.draft_action(1, {**data, "revision": 2})
    reopened.draft_action(1, {"action": "approve", "revision": 3})
    snapshot = Workspace(workspace.root).snapshot()
    assert snapshot["drafts"][0]["planned_on"] == "2027-01-04"
    assert snapshot["publication_queue"]["jobs"] == []


def test_launcher_and_route_isolation(workspaces):
    _, facebook = workspaces
    menu = install()
    assert menu.name == "next-haul-facebook.desktop"
    assert "Name=NextHaul Facebook" in menu.read_text()
    assert '"src.next_haul"' in menu.read_text()

    handler = object.__new__(WorkspaceHandler)
    handler.server = SimpleNamespace(host="127.0.0.1:8766", workspace=facebook)
    handler.headers = {"Host": handler.server.host}
    handler.connection = SimpleNamespace(settimeout=lambda timeout: None)
    replies = []
    handler.reply = lambda status, response: replies.append(status)
    for path in ("/api/instagram", "/api/instagram/connect", "/api/instagram/upload/1",
                 "/api/dry-run", "/api/automation", "/api/facebook/page"):
        handler.path = path
        handler.do_GET()
        assert replies.pop() == 404
        handler.do_POST()
        assert replies.pop() == 404
    handler.path = "/api/next-haul/controls"
    handler.headers["Origin"] = "http://127.0.0.1:8765"
    handler.do_POST()
    assert replies.pop() == 403
    assert facebook.snapshot()["controls"] == {"paused": 1, "dry_run": 1}
