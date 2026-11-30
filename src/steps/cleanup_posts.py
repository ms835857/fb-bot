from __future__ import annotations

import re
from typing import Any

from playwright.sync_api import Locator, Page, TimeoutError as PlaywrightTimeoutError

from ..browser import first_visible, safe_click
from ..utils.logger import console, get_logger, warn
from .cleanup_common import (
    CSV_COLUMNS,
    SafetyStop,
    alert_safety,
    append_csv,
    check_safety,
    normalize,
    pause,
    take_screenshot,
    timestamp,
)

logger = get_logger(__name__)

URL = "https://www.facebook.com/me/allactivity?category_key=YOURACTIVITYPOSTSSCHEMA"
CAP = 25
DELAY_MIN = 8.0
DELAY_MAX = 18.0
POST_MENU = '[aria-label^="More options for"]'

DATE_PATTERN = re.compile(
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2},?\s+\d{4}"
    r"|\b(?:today|yesterday|\d+\s+(?:minute|hour|day|week|month|year)s?\s+ago)\b",
    re.I,
)


def extract_meta(text: str) -> tuple[str, str]:
    lines = [normalize(line) for line in text.splitlines() if normalize(line)]
    joined = " ".join(lines)
    match = DATE_PATTERN.search(joined)
    date = match.group(0) if match else ""
    title_lines = [line for line in lines if not DATE_PATTERN.search(line)]
    title = (title_lines[0] if title_lines else joined)[:120]
    return title, date


def find_rows(page: Page) -> tuple[str, Any]:
    candidates = [
        ("li:has([aria-label^='More options for'])", page.locator('li:has([aria-label^="More options for"])')),
        ('[aria-label^="More options for"]', page.locator('[aria-label^="More options for"]')),
        ("role=article", page.get_by_role("article")),
        ('[data-testid*="activity" i]', page.locator('[data-testid*="activity" i]')),
    ]
    for description, locator in candidates:
        try:
            if locator.count():
                return description, locator
        except Exception:
            continue
    return "", None


def menu_candidates(row: Any) -> list[tuple[str, Any]]:
    candidates: list[tuple[str, Any]] = []
    try:
        if (row.get_attribute("aria-label") or "").startswith("More options for"):
            candidates.append(('[aria-label^="More options for"] (self)', row))
    except Exception:
        pass
    candidates.extend([
        ('[aria-label^="More options for"]', row.locator('[aria-label^="More options for"]')),
        ("role=button[name~='More|Options|Actions']", row.get_by_role("button", name=re.compile(r"more|options|actions", re.I))),
        ('[aria-label*="options" i]', row.locator('[aria-label*="options" i]')),
        ('text="..."', row.get_by_text("...", exact=True)),
    ])
    return candidates


ARCHIVE_CONFIRMATION = re.compile(
    r"^(?:post (?:was )?(?:archived|moved to (?:the )?archive)"
    r"|moved to (?:the )?archive|your post (?:was|has been) (?:archived|moved to (?:the )?archive))[.!]?$",
    re.I,
)
HIDE_ACTION = "Hide from profile"

# The menu button can be the Activity Log's only stable locator. Check its
# surrounding row and stop before entering a container shared with another post.
HAS_HIDDEN_STATUS = """label => {
    const selector = '[aria-label^="More options for"]';
    const matches = Array.from(document.querySelectorAll(selector))
        .filter(button => button.getAttribute('aria-label') === label);
    if (matches.length !== 1) return false;

    let row = matches[0].parentElement;
    for (let depth = 0; row && depth < 8; depth++, row = row.parentElement) {
        if (row.matches('body, main, [role="main"], [role="feed"]') ||
            row.querySelectorAll(selector).length !== 1) break;
        const status = Array.from(row.querySelectorAll('div, span, [aria-label]'))
            .some(node => {
                if (!node.getClientRects().length ||
                    getComputedStyle(node).visibility !== 'visible' ||
                    node.closest('button, [role="button"], [role="menu"], [role="dialog"], [role="alertdialog"]')) {
                    return false;
                }
                const text = (node.getAttribute('aria-label') || node.innerText || '').trim();
                return /^hidden from (?:your )?profile[.!]?$/i.test(text);
            });
        if (status) return true;
        if (row.matches('li, article, [role="listitem"], [role="article"]')) break;
    }
    return false;
}"""


def archive_post(page: Page, archive: Locator) -> tuple[str, str]:
    confirmation = page.get_by_text(ARCHIVE_CONFIRMATION)
    if any(match.is_visible() for match in confirmation.all()):
        return "NEEDS_REVIEW", "A previous confirmation is still visible. No new action was taken."
    try:
        archive.click(timeout=5000)
        confirmation.first.wait_for(state="visible", timeout=6000)
    except PlaywrightTimeoutError:
        return "NEEDS_REVIEW", "Facebook did not confirm the archive. Check Activity Log before retrying."
    return "OK", "Facebook confirmed that the post was archived."


def hide_post(page: Page, option: Locator, label: str | None) -> tuple[str, str]:
    if not label or page.locator(POST_MENU).and_(page.get_by_label(label, exact=True)).count() != 1:
        return "SKIP_NO_ACTION", "The post could not be identified uniquely for verification."
    if page.evaluate(HAS_HIDDEN_STATUS, label):
        return "SKIP_ALREADY_HIDDEN", "Activity Log already marks this post as hidden."
    try:
        option.click(timeout=5000)
        try:
            page.wait_for_function(HAS_HIDDEN_STATUS, arg=label, timeout=4000)
        except PlaywrightTimeoutError:
            title = page.get_by_role("heading", name=re.compile(r"^hide from (?:your )?profile\??$", re.I))
            dialog = page.get_by_role("dialog").or_(page.get_by_role("alertdialog")).filter(has=title)
            confirm = dialog.get_by_role("button", name=re.compile(r"^(?:hide|hide from (?:your )?profile|confirm)$", re.I))
            if confirm.count() != 1 or not confirm.is_visible():
                raise
            confirm.click(timeout=5000)
            page.wait_for_function(HAS_HIDDEN_STATUS, arg=label, timeout=6000)
    except PlaywrightTimeoutError:
        return "NEEDS_REVIEW", "Facebook did not show Hidden from profile on this post. Check Activity Log before retrying."
    return "OK", "Activity Log marks this post as hidden from profile."


def apply_post_action(page: Page, label: str | None) -> tuple[str, str, str]:
    archive = first_visible([
        page.get_by_role("menuitem", name=re.compile(r"^(?:move to )?archive$", re.I)),
        page.get_by_role("button", name="Move to archive", exact=True),
        page.get_by_text("Move to archive", exact=True),
    ])
    if archive is not None:
        status, notes = archive_post(page, archive)
        return "Archive", status, notes

    hide = first_visible([
        page.get_by_role("menuitem", name=HIDE_ACTION, exact=True),
        page.get_by_role("button", name=HIDE_ACTION, exact=True),
        page.get_by_text(HIDE_ACTION, exact=True),
    ])
    if hide is not None:
        status, notes = hide_post(page, hide, label)
        return HIDE_ACTION, status, notes
    return "", "SKIP_NO_ACTION", "Archive and Hide from profile were unavailable."


def run(page: Page, config: dict[str, Any], limit: int, dry_run: bool) -> bool:
    effective = min(max(limit, 1), CAP)
    if limit > CAP:
        warn(f"--limit {limit} exceeds the hard cap of {CAP}; using {effective}.")
    csv_path = config.get("cleanup", {}).get("logs", {}).get("posts", "./logs/cleanup_posts.csv")
    processed: set[str] = set()
    base_row = {"timestamp": timestamp(), "title": "", "date": "", "action": "", "status": "", "selector": "", "notes": ""}

    console.print(f"[bold]Post cleanup[/bold] — {'DRY RUN (no changes)' if dry_run else 'LIVE'} — max {effective} item(s)")
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        check_safety(page, "posts")
        try:
            page.locator('[aria-label^="More options for"]').first.wait_for(state="attached", timeout=20000)
        except Exception:
            warn("Activity Log rows did not render in time.")

        for index in range(effective):
            check_safety(page, "posts")
            row_selector, rows = find_rows(page)
            if rows is None:
                warn("No post rows found. Verify selectors with --clean-posts --dry-run.")
                break

            picked = None
            for position in range(rows.count()):
                row = rows.nth(position)
                try:
                    text = row.inner_text(timeout=5000)
                except Exception:
                    text = ""
                if not text.strip():
                    try:
                        text = row.get_attribute("aria-label") or ""
                    except Exception:
                        text = ""
                key = normalize(text)[:200]
                if not key or key in processed:
                    continue
                picked = (row, text, key, position)
                break
            if picked is None:
                break

            row, text, key, _ = picked
            title, date = extract_meta(text)
            menus = [(desc, locator) for desc, locator in menu_candidates(row) if locator.count()]
            selector = menus[0][0] if menus else "NO_MENU_SELECTOR"
            base_row.update({"timestamp": timestamp(), "title": title, "date": date, "selector": selector,
                             "action": "", "status": "", "notes": ""})

            options = menus[0][1] if menus else None
            label = (
                options.get_attribute("aria-label", timeout=5000)
                if options is not None and options.count() == 1 else None
            )
            if label and page.evaluate(HAS_HIDDEN_STATUS, label):
                base_row.update({"status": "SKIP_ALREADY_HIDDEN", "notes": "Activity Log already marks this post as hidden."})
                console.print(f"[blue]ALREADY HIDDEN[/blue] {title} | {date}")
                append_csv(csv_path, base_row, CSV_COLUMNS["posts"])
                processed.add(key)
                continue

            if dry_run:
                shot = take_screenshot(page, config, "posts", f"post_{index + 1:02d}")
                base_row.update({"status": "DRY_RUN", "action": "inspect only", "notes": f"row_selector={row_selector}; menus={[m[0] for m in menus]}; screenshot={shot}"})
                console.print(f"[cyan]DRY-RUN POST[/cyan] {title} | {date} | {selector}")
                append_csv(csv_path, base_row, CSV_COLUMNS["posts"])
                processed.add(key)
                continue

            if options is None:
                base_row.update({"status": "SKIP_NO_SELECTOR", "notes": normalize(text)[:160]})
                append_csv(csv_path, base_row, CSV_COLUMNS["posts"])
                processed.add(key)
                continue

            if not safe_click(page, options, "Post options menu"):
                base_row.update({"status": "NEEDS_REVIEW", "notes": "Post menu could not be opened automatically."})
                append_csv(csv_path, base_row, CSV_COLUMNS["posts"])
                return False
            check_safety(page, "posts")
            action, status, notes = apply_post_action(page, label)
            base_row.update({"action": action, "status": status, "notes": notes})
            check_safety(page, "posts")
            append_csv(csv_path, base_row, CSV_COLUMNS["posts"])
            if status == "NEEDS_REVIEW":
                warn(notes)
                return False
            if status == "OK":
                console.print(f"[green]{action} confirmed[/green] {title} | {date}")
            else:
                warn(notes)
                page.keyboard.press("Escape")
            processed.add(key)
            if index < effective - 1:
                pause(DELAY_MIN, DELAY_MAX)
                check_safety(page, "posts")
    except SafetyStop as exc:
        alert_safety(page, config, "posts", exc, base_row)
        return False

    console.print(f"[green]Post cleanup finished ({'dry run' if dry_run else 'live'}). Log: {csv_path}[/green]")
    return True
