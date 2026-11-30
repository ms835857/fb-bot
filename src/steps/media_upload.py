from __future__ import annotations

from typing import Any

from playwright.sync_api import Page

from ..browser import first_visible, human_pause, safe_click
from ..utils import resolve_path
from ..utils.logger import get_logger, manual_prompt, warn

logger = get_logger(__name__)
FB_PROFILE = "https://www.facebook.com/me"

ASSETS = (
    ("profile_photo", "profile picture", "./assets/profile_photo.jpg", "headshot JPG"),
    ("cover_banner", "cover photo", "./assets/cover_banner.jpg", "820x312 banner JPG"),
)


def run(page: Page, config: dict[str, Any]) -> bool:
    delays = config["delays"]
    assets = config["profile"]["assets"]
    logger.info("Opening profile page")
    page.goto(FB_PROFILE, wait_until="domcontentloaded", timeout=60000)
    human_pause(delays["min_action_sec"], delays["max_action_sec"])

    for key, label, fallback, hint in ASSETS:
        path = resolve_path(assets.get(key, fallback))
        if not path.is_file():
            warn(f"{path} not found. Place a {hint} there and re-run --step media. Skipping.")
            continue

        trigger = first_visible(
            [
                page.get_by_role("button", name=f"Update {label}"),
                page.get_by_role("button", name=f"Edit {label}"),
                page.get_by_text(f"Update {label}", exact=False),
                page.get_by_text(f"Edit {label}", exact=False),
            ]
        )
        if trigger is None:
            manual_prompt(
                f"Open the {label} editor manually in the browser, then press ENTER here "
                "to continue with the upload instructions."
            )
            warn(f"Automatic file chooser unavailable for {label}; upload {path.name} manually.")
            continue

        try:
            with page.expect_file_chooser(timeout=10000) as chooser_info:
                clicked = safe_click(page, trigger, f"{label} edit button")
            if clicked:
                chooser_info.value.set_files(str(path))
        except Exception as exc:
            warn(f"File chooser did not open for {label} ({type(exc).__name__}).")
            manual_prompt(f"Upload {path.name} manually in the browser, then press ENTER...")
            continue

        human_pause(delays["min_action_sec"], delays["max_action_sec"])
        manual_prompt(
            f"Verify the {label} crop alignment in the browser. Press ENTER to attempt Save."
        )

        save = first_visible(
            [
                page.get_by_role("button", name="Save", exact=True),
                page.get_by_role("button", name="Save photo", exact=False),
                page.get_by_text("Save", exact=True),
            ]
        )
        if save:
            safe_click(page, save, f"Save {label}")
        else:
            manual_prompt(f"Click Save for the {label} manually, then press ENTER...")
        human_pause(delays["min_action_sec"], delays["max_action_sec"])
        logger.info("Media step finished for %s", label)

    return True
