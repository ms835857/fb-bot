import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from src.dashboard.credentials import Credentials
from src.dashboard import next_haul_meta as meta

PAGE_ID = "123456789"
VERSION = "v27.0"
USER_TOKEN = "synthetic_user_token"
PAGE_TOKEN = "synthetic_page_token"
PERMISSIONS = {"data": [{"permission": name, "status": "granted"} for name in sorted(meta.READ_SCOPES)]}


@pytest.fixture
def connection(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    return meta.PageConnection(Credentials("next-haul-facebook"))


def connect(connection, page_id=PAGE_ID):
    connection.connect({"page_id": page_id, "version": VERSION, "token": USER_TOKEN})


def test_connect_paginates_pins_page_and_persists_only_page_token(connection, monkeypatch):
    graph = Mock(side_effect=[
        PERMISSIONS,
        {"data": [], "paging": {"next": "https://example.invalid/", "cursors": {"after": "next"}}},
        {"data": [{"id": PAGE_ID, "access_token": PAGE_TOKEN}]},
        {"id": PAGE_ID, "name": "NextHaul"},
        {"id": PAGE_ID, "name": "NextHaul"},
    ])
    monkeypatch.setattr(meta, "graph_get", graph)
    connect(connection)
    assert [call.args[1:3] for call in graph.call_args_list] == [
        ("me/permissions", USER_TOKEN), ("me/accounts", USER_TOKEN),
        ("me/accounts", USER_TOKEN), ("me", PAGE_TOKEN),
    ]
    assert graph.call_args_list[2].kwargs["after"] == "next"
    assert connection.status()["mode"] == "read_only"
    assert connection.status()["page_id"] == PAGE_ID
    saved = connection.credentials.read(meta.CREDENTIAL)
    assert saved["token"] == PAGE_TOKEN
    assert USER_TOKEN not in json.dumps(saved)
    assert PAGE_TOKEN not in json.dumps(connection.status())
    with pytest.raises(ValueError, match="pinned"):
        connect(connection, "987654321")
    assert graph.call_count == 4
    connection.recheck({})
    assert graph.call_args.args[1:3] == ("me", PAGE_TOKEN)


def test_empty_managed_list_looks_up_expected_page_directly(connection, monkeypatch):
    graph = Mock(side_effect=[
        PERMISSIONS,
        {"data": []},
        {"id": PAGE_ID, "name": "NextHaul", "access_token": PAGE_TOKEN},
        {"id": PAGE_ID, "name": "NextHaul"},
    ])
    monkeypatch.setattr(meta, "graph_get", graph)
    connect(connection)
    assert graph.call_args_list[2].args == (VERSION, PAGE_ID, USER_TOKEN)
    assert graph.call_args_list[2].kwargs == {"fields": "id,name,access_token"}
    assert graph.call_args_list[3].args == (VERSION, "me", PAGE_TOKEN)
    assert connection.status()["page_id"] == PAGE_ID


@pytest.mark.parametrize("page", [{"id": PAGE_ID}, {"id": "987654321", "access_token": PAGE_TOKEN}])
def test_direct_lookup_requires_matching_id_and_token(connection, monkeypatch, page):
    graph = Mock(side_effect=[PERMISSIONS, {"data": []}, page])
    monkeypatch.setattr(meta, "graph_get", graph)
    with pytest.raises(ValueError, match="did not return a Page token"):
        connect(connection)
    assert graph.call_count == 3
    assert connection.credentials.read(meta.CREDENTIAL) == {}


@pytest.mark.parametrize("permissions,message", [
    ({"data": []}, "Grant pages_show_list"),
    ({"data": [*PERMISSIONS["data"], {"permission": "pages_manage_posts", "status": "granted"}]}, "additional permissions"),
])
def test_rejects_missing_and_excess_permissions(connection, monkeypatch, permissions, message):
    graph = Mock(return_value=permissions)
    monkeypatch.setattr(meta, "graph_get", graph)
    with pytest.raises(ValueError, match=message):
        connect(connection)
    assert graph.call_count == 1
    assert connection.credentials.read(meta.CREDENTIAL) == {}


@pytest.mark.parametrize("identity", [
    {"id": "987654321", "name": "NextHaul"},
    {"id": PAGE_ID, "name": "Another Page"},
])
def test_never_saves_mismatched_page(connection, monkeypatch, identity):
    monkeypatch.setattr(meta, "graph_get", Mock(side_effect=[
        PERMISSIONS, {"data": [{"id": PAGE_ID, "access_token": PAGE_TOKEN}]}, identity,
    ]))
    with pytest.raises(ValueError, match="did not confirm"):
        connect(connection)
    assert connection.credentials.read(meta.CREDENTIAL) == {}


def test_transport_uses_official_get_and_sanitizes_meta_errors(monkeypatch):
    opener = Mock()
    opener.open.side_effect = HTTPError(
        "https://graph.facebook.com/v27.0/me", 400, "Raw error", {},
        io.BytesIO(json.dumps({"error": {"code": 190, "error_subcode": 463, "message": PAGE_TOKEN}}).encode()),
    )
    monkeypatch.setattr(meta, "build_opener", Mock(return_value=opener))
    with pytest.raises(ValueError, match="Page identity verification.*code 190, subcode 463") as error:
        meta.graph_get(VERSION, "me", PAGE_TOKEN, fields="id,name")
    assert PAGE_TOKEN not in str(error.value)
    request = opener.open.call_args.args[0]
    assert request.get_method() == "GET"
    assert request.full_url == "https://graph.facebook.com/v27.0/me?fields=id%2Cname"
    assert request.get_header("Authorization") == "Bearer " + PAGE_TOKEN
    with pytest.raises(ValueError):
        meta.graph_get(VERSION, "other-page/feed", PAGE_TOKEN)
    assert opener.open.call_count == 1


def test_token_rejection_identifies_user_token_lookup():
    error = {"code": 190, "error_subcode": 467, "message": USER_TOKEN}
    message = meta.graph_error(error, PAGE_ID)
    assert "Explorer User Token" in message
    assert "looking up the Page directly" in message
    assert "code 190, subcode 467" in message
    assert USER_TOKEN not in message


def test_direct_lookup_request_uses_get_with_only_the_numeric_page_path(monkeypatch):
    opener = Mock()
    opener.open.return_value.__enter__ = Mock(return_value=io.BytesIO(b'{"id":"123456789"}'))
    opener.open.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(meta, "build_opener", Mock(return_value=opener))
    assert meta.graph_get(VERSION, PAGE_ID, USER_TOKEN, fields="id,name,access_token")["id"] == PAGE_ID
    request = opener.open.call_args.args[0]
    assert request.get_method() == "GET"
    assert request.full_url == f"https://graph.facebook.com/{VERSION}/{PAGE_ID}?fields=id%2Cname%2Caccess_token"
    assert USER_TOKEN not in request.full_url
