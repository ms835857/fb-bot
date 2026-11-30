from __future__ import annotations

from typing import Any

from playwright.sync_api import Page

from ..browser import human_pause
from ..utils.logger import console, get_logger, manual_prompt

logger = get_logger(__name__)
SETTINGS = (
    "https://www.facebook.com/settings?tab=privacy",
    "https://www.facebook.com/settings?tab=followers",
)

CHECKLIST = [
    "Who can see your future posts: Public",
    "Who can see and follow your profile: Everyone / Public",
    "Followers can be turned on so non-friends in trucking groups can follow you",
    "Message requests from people you are not friends with: enabled",
    "Review 'See all people who liked your Page/profile' audience",
    "Limit past posts intended only for friends and family",
    "Hide old friend lists and unrelated personal photos from strangers",
    "Verify your Work entry and bio are visible to Public",
]


def run(page: Page, config: dict[str, Any]) -> bool:
    delays = config["delays"]
    for url in SETTINGS:
        logger.info("Opening %s", url)
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        human_pause(delays["min_action_sec"], delays["max_action_sec"])

    console.print("[bold]Privacy audit checklist[/bold]")
    for item in CHECKLIST:
        console.print(f"  [ ] {item}")
    manual_prompt(
        "Review the settings in the browser. Toggle Public Posts / Followers on if needed, "
        "then press ENTER when finished..."
    )
    return True
