from pathlib import Path
from unittest.mock import Mock

import pytest

from src.dashboard import browser_manager


@pytest.mark.parametrize("url", [
    "http://www.facebook.com/groups/example",
    "https://www.facebook.com.evil.test/groups/example",
    "https://someone@www.facebook.com/groups/example",
    "https://www.facebook.com/groups/..",
    "https://www.facebook.com/groups/example?redirect=other",
])
def test_untrusted_destinations_rejected(url):
    with pytest.raises(ValueError):
        browser_manager.target_url("facebook", url)


def test_companion_reuses_visible_isolated_contexts(tmp_path, monkeypatch):
    driver = Mock()
    driver.chromium.launch_persistent_context.side_effect = [Mock(pages=[Mock()], cookies=Mock(return_value=[])) for _ in range(2)]
    launch = Mock(return_value=driver)
    monkeypatch.setattr(browser_manager, "sync_playwright", lambda: Mock(start=launch))
    manager = browser_manager.BrowserManager(tmp_path)
    try:
        assert manager.status() == {"facebook": "NOT_RUNNING", "instagram": "NOT_RUNNING"}
        assert manager.open("facebook")["state"] == "LOGIN_REQUIRED"
        assert manager.open("instagram")["state"] == "LOGIN_REQUIRED"
        manager.open("facebook", "https://facebook.com/groups/example")
        calls = driver.chromium.launch_persistent_context.call_args_list
        assert [Path(call.args[0]).name for call in calls] == ["facebook_operator", "instagram_operator"]
        assert all(call.kwargs["headless"] is False for call in calls)
    finally:
        manager.close()


def test_session_health_uses_platform_cookie_without_returning_its_value():
    worker = object.__new__(browser_manager.OperatorBrowser)
    worker.origin = "https://www.instagram.com"
    worker.cookie = "ds_user_id"
    context = Mock(pages=[Mock()])
    context.cookies.return_value = [{"name": "c_user", "value": "sample"}]
    worker.refresh(context)
    assert worker.state == "LOGIN_REQUIRED"
    context.cookies.return_value = [{"name": "ds_user_id", "value": "sample"}]
    worker.refresh(context)
    assert worker.state == "ACTIVE"
    context.pages.clear()
    worker.refresh(context)
    assert worker.state == "NOT_RUNNING"
