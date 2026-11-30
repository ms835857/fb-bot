from __future__ import annotations

from typing import Any

from playwright.sync_api import Page

from ..browser import first_visible, human_pause, human_type, safe_click
from ..utils.logger import console, get_logger, manual_prompt, warn

logger = get_logger(__name__)
FB_ABOUT = "https://www.facebook.com/me/about_work_and_education"


def _fill(page: Page, labels: list[str], value: str, field_name: str) -> bool:
    field = first_visible([locator for label in labels for locator in (
        page.get_by_role("textbox", name=label, exact=False),
        page.get_by_label(label, exact=False),
    )])
    if field is None:
        warn(f"Could not locate the {field_name} field. Fill it manually when prompted.")
        manual_prompt(f"Fill '{field_name}' = {value!r} manually, then press ENTER...")
        return False
    human_type(field, value)
    return True


def run(page: Page, config: dict[str, Any]) -> bool:
    delays = config["delays"]
    work = config["profile"]["work"]

    logger.info("Opening Work and Education page")
    page.goto(FB_ABOUT, wait_until="domcontentloaded", timeout=60000)
    human_pause(delays["min_action_sec"], delays["max_action_sec"])

    add = first_visible(
        [
            page.get_by_role("button", name="Add workplace", exact=False),
            page.get_by_role("button", name="Add Work", exact=False),
            page.get_by_text("Add workplace", exact=False),
        ]
    )
    if add is None:
        manual_prompt("Open the Add Workplace form manually in the browser, then press ENTER...")
    else:
        safe_click(page, add, "Add workplace")
        human_pause(delays["min_action_sec"], delays["max_action_sec"])

    _fill(page, ["Position", "Job title"], work["position"], "Position")
    _fill(page, ["Company"], work["company"], "Company")
    _fill(page, ["City/Town", "City", "Location"], work["city"], "City/Town")
    _fill(page, ["Description"], work["description"].strip(), "Description")

    audience = first_visible(
        [
            page.get_by_role("button", name="Public", exact=False),
            page.locator('[aria-label*="Audience" i]'),
            page.locator('[aria-label*="Globe" i]'),
        ]
    )
    if audience:
        safe_click(page, audience, "Audience selector")
        human_pause(delays["min_action_sec"], delays["max_action_sec"])
        public_option = first_visible(
            [
                page.get_by_role("menuitem", name="Public", exact=False),
                page.get_by_text("Public", exact=True),
            ]
        )
        if public_option:
            safe_click(page, public_option, "Public audience")
        else:
            manual_prompt("Select Public audience manually, then press ENTER...")
    else:
        warn("Audience selector not found. Verify Work entry visibility is Public manually.")

    save = first_visible(
        [
            page.get_by_role("button", name="Save", exact=True),
            page.get_by_role("button", name="Save changes", exact=False),
        ]
    )
    if save:
        safe_click(page, save, "Save work entry")
    else:
        manual_prompt("Click Save for the Work entry manually, then press ENTER...")
    human_pause(delays["min_action_sec"], delays["max_action_sec"])
    console.print("[green]Work and About step complete.[/green]")
    return True
