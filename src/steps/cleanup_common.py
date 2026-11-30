from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Locator, Page

from ..browser import human_pause
from ..utils import resolve_path
from ..utils.logger import console, get_logger, warn

logger = get_logger(__name__)

BLOCKER_TEXTS = (
    "temporarily blocked",
    "action blocked",
    "security checkpoint",
    "checkpoint",
    "captcha",
    "are you a robot",
    "verify your identity",
    "confirm your identity",
    "unusual activity",
    "suspicious activity",
    "we detected",
    "you can't use this feature right now",
    "you cannot use this feature right now",
    "this action was blocked",
)

BLOCKER_URLS = ("checkpoint", "captcha", "security", "blocked", "/help/", "identity")


class SafetyStop(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def check_safety(page: Page, task: str) -> None:
    url = (page.url or "").lower()
    for part in BLOCKER_URLS:
        if part in url:
            raise SafetyStop(f"Blocker URL detected ({part}): {page.url}")
    try:
        body = page.locator("body").inner_text(timeout=5000).lower()
    except Exception:
        body = ""
    for needle in BLOCKER_TEXTS:
        if needle in body:
            raise SafetyStop(f"Blocker text detected: '{needle}'")
    try:
        dialog = page.get_by_role("alertdialog")
        if dialog.count() and dialog.first.is_visible():
            text = dialog.first.inner_text().lower()
            if any(word in text for word in ("warning", "blocked", "verify", "security", "captcha")):
                raise SafetyStop(f"Warning dialog detected: {text[:160]}")
    except SafetyStop:
        raise
    except Exception:
        pass


def alert_safety(page: Page, config: dict[str, Any], task: str, exc: SafetyStop, row: dict[str, str]) -> None:
    console.print(f"[bold red]SAFETY STOP ({task}): {exc.reason}[/bold red]")
    console.print("[bold red]No further actions will be performed in this run.[/bold red]")
    logger.error("Safety stop during %s: %s", task, exc.reason)
    try:
        screenshot = take_screenshot(page, config, task, "SAFETY_STOP")
        console.print(f"[red]Blocker screenshot: {screenshot}[/red]")
    except Exception:
        pass
    row["status"] = "SAFETY_STOP"
    row["notes"] = exc.reason[:200]
    csv_path = config.get("cleanup", {}).get("logs", {}).get(task, f"./logs/cleanup_{task}.csv")
    append_csv(csv_path, row, CSV_COLUMNS[task])


CSV_COLUMNS: dict[str, tuple[str, ...]] = {
    "posts": ("timestamp", "title", "date", "action", "status", "selector", "notes"),
    "groups": ("timestamp", "group_name", "group_url", "decision", "status", "selector", "notes"),
    "friends": ("timestamp", "friend_name", "profile_url", "decision", "status", "selector", "notes"),
}


def append_csv(path: str, row: dict[str, str], columns: tuple[str, ...]) -> None:
    target = resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    new_file = not target.is_file()
    with target.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        if new_file:
            writer.writeheader()
        writer.writerow({key: row.get(key, "") for key in columns})


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def protected_keys(name: str, url: str) -> set[str]:
    keys = {normalize(name), normalize(url)}
    if url:
        keys.add(normalize(url.rstrip("/").rsplit("/", 1)[-1]))
        if "id=" in url:
            keys.add(normalize(url.split("id=", 1)[1].split("&", 1)[0]))
        try:
            parsed = urlsplit(url)
        except ValueError:
            return {key for key in keys if key}
        if parsed.hostname in {"facebook.com", "www.facebook.com", "m.facebook.com"}:
            path = parsed.path.rstrip("/")
            if path == "/profile.php":
                profile_id = parse_qs(parsed.query).get("id", [""])[0]
                if profile_id.isdecimal():
                    keys.add(f"https://www.facebook.com/profile.php?id={profile_id}")
            elif match := re.fullmatch(r"/people/[^/]+/([0-9]+)", path):
                keys.add(f"https://www.facebook.com/profile.php?id={match[1]}")
            elif path:
                keys.add(normalize(f"https://www.facebook.com{path}/"))
    return {key for key in keys if key}


def load_whitelist(path: str, required: bool) -> set[str]:
    target = resolve_path(path)
    if not target.is_file():
        if required:
            raise ValueError(f"Whitelist missing: {target}. Create it before a live cleanup run.")
        warn(f"Whitelist missing ({target}); dry run will report everything as unprotected.")
        return set()
    entries = {
        normalize(line)
        for line in target.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    if required and not entries:
        raise ValueError(f"Whitelist is empty ({target}). Add at least one protected entry.")
    logger.info("Loaded %d whitelist entries from %s", len(entries), target)
    return entries


def describe(locator: Locator) -> dict[str, str]:
    info: dict[str, str] = {}
    try:
        first = locator.first
        info["tag"] = first.evaluate("(el) => el.tagName.toLowerCase()")
        info["text"] = normalize(first.inner_text() or "")[:160]
        for attribute in ("aria-label", "href", "data-testid", "role"):
            value = first.get_attribute(attribute)
            if value:
                info[attribute] = value
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def take_screenshot(page: Page, config: dict[str, Any], task: str, label: str) -> Path:
    log_dir = resolve_path("./logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_label = re.sub(r"[^A-Za-z0-9_-]+", "_", label)[:60]
    target = log_dir / f"{task}_{safe_label}_{stamp}.png"
    page.screenshot(path=str(target), full_page=False)
    return target


def pause(min_sec: float, max_sec: float) -> None:
    human_pause(min_sec, max_sec)


def timestamp() -> str:
    return datetime.now().isoformat(timespec="seconds")
