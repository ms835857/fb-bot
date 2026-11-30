from __future__ import annotations

from typing import Any

from playwright.sync_api import Page

from ..browser import first_visible, human_pause, human_type, safe_click
from ..utils.logger import console, get_logger, manual_prompt, warn

logger = get_logger(__name__)
FB_PROFILE = "https://www.facebook.com/me"


def run(page: Page, config: dict[str, Any]) -> bool:
    delays = config["delays"]
    profile = config["profile"]
    limit = int(profile.get("bio_max_length", 101))
    bio = profile["bio"].strip()

    if len(bio) > limit:
        warn(f"Bio is {len(bio)} chars (limit {limit}). Truncating to avoid Facebook rejection.")
        bio = bio[:limit].rstrip()

    logger.info("Opening profile page for bio update (%d chars)", len(bio))
    page.goto(FB_PROFILE, wait_until="domcontentloaded", timeout=60000)
    human_pause(delays["min_action_sec"], delays["max_action_sec"])

    trigger = first_visible(
        [
            page.get_by_role("button", name="Edit bio"),
            page.get_by_role("button", name="Add bio"),
            page.get_by_role("button", name="Edit intro", exact=False),
            page.get_by_text("Edit bio", exact=False),
            page.get_by_text("Add bio", exact=False),
        ]
    )
    if trigger is None:
        manual_prompt("Open the Bio editor manually in the browser, then press ENTER...")
        return False

    safe_click(page, trigger, "Edit bio")
    human_pause(delays["min_action_sec"], delays["max_action_sec"])

    field = first_visible(
        [
            page.get_by_role("textbox", name="Bio", exact=False),
            page.get_by_placeholder("Bio", exact=False),
            page.locator('textarea[aria-label*="Bio" i]'),
        ]
    )
    if field is None:
        manual_prompt("Click the Bio text field manually in the browser, then press ENTER...")
        return False

    human_type(field, bio)
    human_pause(delays["min_action_sec"], delays["max_action_sec"])

    save = first_visible(
        [
            page.get_by_role("button", name="Save", exact=True),
            page.get_by_role("button", name="Save changes", exact=False),
        ]
    )
    if save:
        safe_click(page, save, "Save bio")
    else:
        manual_prompt("Click Save for the bio manually, then press ENTER...")
    human_pause(delays["min_action_sec"], delays["max_action_sec"])
    console.print("[green]Bio step complete.[/green]")
    return True
