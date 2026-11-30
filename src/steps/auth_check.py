from __future__ import annotations

import sys
import time
from typing import Any

from playwright.sync_api import Page

from ..browser import human_pause
from ..utils import resolve_path
from ..utils.logger import console, get_logger, manual_prompt, warn

logger = get_logger(__name__)
FB_HOME = "https://www.facebook.com/"


def is_logged_in(page: Page) -> bool:
    try:
        if page.get_by_role("link", name="Your profile").count() > 0:
            return True
        if page.locator('[aria-label="Your profile"]').count() > 0:
            return True
        if (
            page.get_by_role("link", name="Menu").count() > 0
            and page.get_by_text("What's on your mind", exact=False).count() > 0
        ):
            return True
    except Exception:
        return False
    return False


def wait_for_manual_login(page: Page, timeout_sec: int) -> bool:
    console.print(
        "[yellow]Complete login / 2FA / checkpoint in the browser window. "
        f"Checking every 5 seconds for up to {timeout_sec}s...[/yellow]"
    )
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            if is_logged_in(page):
                return True
        except Exception:
            pass
        time.sleep(5)
    return False


def run(page: Page, config: dict[str, Any]) -> bool:
    delays = config["delays"]
    logger.info("Opening Facebook home page")
    page.goto(FB_HOME, wait_until="domcontentloaded", timeout=60000)
    human_pause(delays["min_action_sec"], delays["max_action_sec"])

    if is_logged_in(page):
        logger.info("Existing session detected")
    elif sys.stdin.isatty():
        manual_prompt(
            "Please complete login / 2FA / checkpoint manually in the browser window, "
            "then press ENTER here to continue..."
        )
        page.goto(FB_HOME, wait_until="domcontentloaded", timeout=60000)
        human_pause(delays["min_action_sec"], delays["max_action_sec"])
        if not is_logged_in(page):
            warn("Session was not confirmed. Re-run --step auth after logging in.")
            return False
    else:
        timeout = int(config["browser"].get("login_wait_sec", 600))
        if not wait_for_manual_login(page, timeout):
            warn("Session was not confirmed before the timeout. Re-run --step auth after logging in.")
            return False

    state_path = resolve_path(config["browser"]["user_data_dir"]) / "storage_state.json"
    page.context.storage_state(path=str(state_path))
    logger.info("Session state saved to %s", state_path)
    console.print("[green]Auth check complete.[/green]")
    return True
