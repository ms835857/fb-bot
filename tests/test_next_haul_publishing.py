import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from src.dashboard import next_haul_meta as meta
from src.dashboard import next_haul_publishing as publishing
from src.dashboard.next_haul import Workspace

PAGE = "123456789"
APP = "987654321"
SHORT = "synthetic_short_user"
LONG = "synthetic_long_user"
PAGE_TOKEN = "synthetic_reusable_page"
SECRET = "synthetic_app_secret"
FORM = {"app_id": APP, "app_secret": SECRET, "token": SHORT}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    workspace = Workspace(tmp_path / "workspace")
    workspace.credentials.save(meta.CREDENTIAL, {
        "token": "synthetic_read_only", "page_id": PAGE, "version": "v27.0", "verified_at": "test"
    })
    details = {
        "is_valid": True, "app_id": APP, "type": "PAGE", "profile_id": PAGE,
        "scopes": sorted(publishing.REQUIRED_SCOPES), "expires_at": 0, "data_access_expires_at": 0,
        "granular_scopes": [{"scope": "pages_manage_posts", "target_ids": [PAGE]}],
    }
    exchange = Mock(return_value=LONG)
    discover = Mock(return_value=PAGE_TOKEN)
    debugger = Mock(return_value={"data": details})
    monkeypatch.setattr(publishing, "exchange_user_token", exchange)
    monkeypatch.setattr(publishing, "discover_page", discover)
    monkeypatch.setattr(publishing, "graph_get", debugger)
    monkeypatch.setattr(publishing, "verified_page_name", Mock(return_value="NextHaul"))
    return workspace, details, exchange, discover, debugger


def test_keeps_only_verified_reusable_page_token_across_restart(setup):
    workspace, _, exchange, discover, debugger = setup
    workspace.publishing.connect(FORM)
    exchange.assert_called_once_with("v27.0", APP, SECRET, SHORT)
    discover.assert_called_once_with("v27.0", LONG, PAGE, publishing=True)
    debugger.assert_called_once_with("v27.0", "debug_token", LONG, input_token=PAGE_TOKEN)
    reopened = Workspace(workspace.root)
    assert reopened.publishing.token_for(PAGE) == PAGE_TOKEN
    assert reopened.credentials.read(meta.CREDENTIAL)["token"] == "synthetic_read_only"
    public = json.dumps(reopened.snapshot())
    assert all(value not in public for value in (SECRET, SHORT, LONG, PAGE_TOKEN))
    saved = json.dumps(reopened.credentials.read(publishing.CREDENTIAL))
    assert all(value not in saved for value in (SECRET, SHORT, LONG))
    assert reopened.publishing.status()["expires_at"] == "0"


@pytest.mark.parametrize("change,message", [
    ({"profile_id": "1"}, "different Page"),
    ({"app_id": "1"}, "selected app"),
    ({"type": "USER"}, "valid Page token"),
    ({"is_valid": False}, "valid Page token"),
    ({"scopes": ["pages_read_engagement"]}, "pages_manage_posts"),
    ({"granular_scopes": [{"scope": "pages_manage_posts", "target_ids": ["1"]}]}, "do not cover"),
    ({"expires_at": 1}, "usable Page token expiration"),
])
def test_rejects_bad_credentials_without_saving(setup, change, message):
    workspace, details, *_ = setup
    details.update(change)
    with pytest.raises(ValueError, match=message):
        workspace.publishing.connect(FORM)
    assert workspace.publishing.status() is None


def test_exchange_request_has_fixed_official_endpoint(monkeypatch):
    response = Mock(return_value={"access_token": LONG})
    monkeypatch.setattr(meta, "graph_response", response)
    assert meta.exchange_user_token("v27.0", APP, SECRET, SHORT) == LONG
    request = response.call_args.args[0]
    url = urlsplit(request.full_url)
    assert (url.scheme, url.netloc, url.path, request.get_method()) == (
        "https", "graph.facebook.com", "/v27.0/oauth/access_token", "GET"
    )
    assert parse_qs(url.query)["grant_type"] == ["fb_exchange_token"]
