from __future__ import annotations

import random
import time
from pathlib import Path
from typing import Any, Iterable

from playwright.sync_api import BrowserContext, Locator, Page, sync_playwright

from .utils.logger import get_logger, manual_prompt, warn

logger = get_logger(__name__)


def get_browser_context(config: dict[str, Any]) -> tuple[Any, BrowserContext]:
    browser_cfg = config["browser"]
    user_data_dir = Path(browser_cfg["user_data_dir"]).expanduser()
    if not user_data_dir.is_absolute():
        from .utils import PROJECT_ROOT

        user_data_dir = (PROJECT_ROOT / user_data_dir).resolve()
    user_data_dir.mkdir(parents=True, exist_ok=True)

    playwright = sync_playwright().start()
    context = playwright.chromium.launch_persistent_context(
        user_data_dir=str(user_data_dir),
        headless=bool(browser_cfg.get("headless", False)),
        viewport=browser_cfg.get("viewport", {"width": 1366, "height": 768}),
        slow_mo=int(browser_cfg.get("slow_mo_ms", 0)),
        args=["--disable-blink-features=AutomationControlled"],
    )
    logger.info("Persistent Chromium session started at %s", user_data_dir)
    return playwright, context


def human_pause(min_sec: float, max_sec: float) -> None:
    duration = random.uniform(min_sec, max_sec)
    logger.info("Human-like pause: %.1fs", duration)
    time.sleep(duration)


def nudge_mouse(page: Page) -> None:
    viewport = page.viewport_size or {"width": 1366, "height": 768}
    page.mouse.move(
        random.randint(120, max(121, viewport["width"] - 120)),
        random.randint(120, max(121, viewport["height"] - 120)),
        steps=random.randint(5, 15),
    )


def first_visible(locators: Iterable[Locator]) -> Locator | None:
    for locator in locators:
        try:
            if locator.is_visible():
                return locator
        except Exception:
            continue
    return None


def safe_click(page: Page, locator: Locator, step_name: str) -> bool:
    try:
        nudge_mouse(page)
        locator.scroll_into_view_if_needed(timeout=7000)
        locator.click(timeout=7000)
        logger.info("Clicked: %s", step_name)
        return True
    except Exception as exc:
        warn(f"Could not click '{step_name}' automatically ({type(exc).__name__}).")
        manual_prompt(
            f"Click '{step_name}' in the browser window, then press ENTER here to continue..."
        )
        return False


def human_type(locator: Locator, text: str) -> None:
    locator.click(timeout=7000)
    locator.press("ControlOrMeta+A", timeout=7000)
    locator.press("Backspace", timeout=7000)
    for character in text:
        locator.type(character, delay=random.randint(35, 95))
    logger.info("Typed %d characters with human-like keystroke delays", len(text))
