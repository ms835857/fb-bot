import io
import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest

from src.dashboard import next_haul_operations as operations
from src.dashboard.next_haul import Workspace
from src.dashboard.next_haul_meta import CREDENTIAL as READ_ONLY, MetaRequestError
from src.dashboard.next_haul_publishing import CREDENTIAL as PUBLISHING

PAGE = "1553502031173398"
TOKEN = "synthetic_secret_token"
NOW = 2_000_000_000
IMAGE = b"\x89PNG\r\n\x1a\n" + b"testing backup"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "credentials"))
    workspace = Workspace(tmp_path / "workspace")
    workspace.credentials.save(READ_ONLY, {"page_id": PAGE, "version": "v27.0", "verified_at": "fixture"})
    monkeypatch.setattr(operations.time, "time", lambda: NOW)
    return workspace


def connect(app, expiry="0", generation="first"):
    app.credentials.save(PUBLISHING, {"page_id": PAGE, "verified_at": generation, "token": TOKEN,
                                     "expires_at": "0", "data_access_expires_at": expiry})


def test_health_checks_are_read_only_and_scoped_to_current_credentials(app, monkeypatch):
    verify = Mock(return_value="NextHaul")
    monkeypatch.setattr(operations, "verified_page_name", verify)
    assert app.operations.health()["status"] == "missing"
    connect(app, str(NOW + 86_400))
    assert app.operations.health()["status"] == "expiring"
    app.operations.check(automatic=True)
    app.operations.check(automatic=True)
    verify.assert_called_once_with("v27.0", PAGE, TOKEN)
    assert app.operations.health()["last_result"] == "reachable"
    verify.side_effect = MetaRequestError({"code": 190, "message": TOKEN}, "me", "GET")
    app.operations.check()
    reopened = Workspace(app.root)
    assert reopened.operations.health()["status"] == "reauthorize"
    assert TOKEN not in repr(reopened.operations.snapshot())
    connect(reopened, generation="replacement")
    assert reopened.operations.health()["status"] == "unchecked"


def test_expired_token_does_not_trigger_api_call(app, monkeypatch):
    connect(app, str(NOW - 1))
    verify = Mock()
    monkeypatch.setattr(operations, "verified_page_name", verify)
    app.operations.check()
    assert app.operations.health()["status"] == "reauthorize"
    verify.assert_not_called()


def test_backup_restore_rehearsal_preserves_live_controls_and_excludes_secrets(app):
    connect(app)
    app.controls({"paused": False, "dry_run": False})
    app.upload(io.BytesIO(IMAGE), len(IMAGE), "image/png", "truck.png")
    asset_id = app.snapshot()["assets"][0]["id"]
    app.create_draft({"title": "Truck", "caption": "Original", "asset_id": asset_id})
    backup_id = app.operations.backup()
    directory = app.operations.backups / backup_id
    assert {entry.name for entry in directory.iterdir()} == {"next-haul.sqlite3", "media"}
    assert (directory / "media" / asset_id).read_bytes() == IMAGE
    with closing(sqlite3.connect(directory / "next-haul.sqlite3")) as saved:
        assert saved.execute("SELECT caption FROM drafts").fetchone() == ("Original",)
    assert TOKEN.encode() not in (directory / "next-haul.sqlite3").read_bytes()
    app.operations.rehearse({"backup_id": backup_id})
    assert app.snapshot()["controls"] == {"paused": 0, "dry_run": 0}
    assert [p.name for p in app.operations.backups.iterdir()] == [backup_id]
    (directory / "media" / asset_id).write_bytes(IMAGE + b"changed")
    with pytest.raises(ValueError, match="match its saved version"):
        app.operations.rehearse({"backup_id": backup_id})
    assert (app.media / asset_id).read_bytes() == IMAGE
