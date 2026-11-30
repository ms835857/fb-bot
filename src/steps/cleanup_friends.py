from __future__ import annotations

from typing import Any

from playwright.sync_api import Page

from ..browser import first_visible, safe_click
from ..utils.logger import console, get_logger, warn
from .cleanup_common import (
    CSV_COLUMNS,
    SafetyStop,
    alert_safety,
    append_csv,
    check_safety,
    load_whitelist,
    normalize,
    pause,
    protected_keys,
    take_screenshot,
    timestamp,
)

logger = get_logger(__name__)

URL = "https://www.facebook.com/friends/list"
CAP = 15
DELAY_MIN = 15.0
DELAY_MAX = 30.0


def find_buttons(page: Page) -> tuple[str, Any]:
    candidates = [
        ('[aria-label="More"]', page.locator('[aria-label="More"]')),
        ('role=button[name="Friends"]', page.get_by_role("button", name="Friends", exact=True)),
        ('[aria-label*="Friends" i]', page.locator('[aria-label*="Friends" i]')),
        ('text="Friends"', page.get_by_text("Friends", exact=True)),
    ]
    for description, locator in candidates:
        try:
            if locator.count():
                return description, locator
        except Exception:
            continue
    return "", None


def row_meta(button: Any) -> dict[str, str]:
    return button.evaluate(
        """(el) => {
            let node = el;
            let text = '';
            let texts = [];
            for (let i = 0; i < 7 && node; i++) {
                node = node.parentElement;
                if (node && node.innerText && node.innerText.trim()) texts.push(node.innerText.trim());
            }
            text = texts.join(String.fromCharCode(10));
            let href = '';
            let link_text = '';
            node = el;
            for (let i = 0; i < 6 && node; i++) {
                node = node.parentElement;
                if (!node) break;
                const links = Array.from(node.querySelectorAll('a[href]'));
                const match = links.find(a =>
                    a.href.includes('facebook.com') && !a.href.includes('/friends/') && a.innerText.trim()
                );
                if (match) { href = match.href; link_text = match.innerText.trim(); break; }
            }
            return { text: text.slice(0, 1000), href: href, link_text: link_text.slice(0, 200) };
        }"""
    )


def friend_name(meta: dict[str, str]) -> str:
    lines = [normalize(line) for line in meta.get("text", "").splitlines() if normalize(line)]
    for line in lines:
        lowered = line.lower()
        if lowered.startswith("mutual friends") or lowered.startswith("followed by") or lowered == "more":
            continue
        return line[:120]
    link_text = normalize(meta.get("link_text", ""))
    if link_text:
        return link_text[:120]
    href = meta.get("href", "")
    return normalize(href.rstrip("/").rsplit("/", 1)[-1])[:120]


def unfriend(page: Page) -> str | None:
    option = first_visible(
        [
            page.get_by_role("menuitem", name="Unfriend", exact=False),
            page.get_by_role("menuitem", name="Remove from friends", exact=False),
            page.get_by_text("Unfriend", exact=False),
        ]
    )
    if option is None:
        return None
    safe_click(page, option, "Unfriend option")
    pause(1.0, 2.0)
    dialog = page.get_by_role("dialog")
    confirm = first_visible(
        [
            dialog.get_by_role("button", name="Unfriend", exact=False),
            dialog.get_by_role("button", name="Remove", exact=False),
            dialog.get_by_role("button", name="Confirm", exact=True),
            page.get_by_role("button", name="Unfriend", exact=True),
        ]
    )
    if confirm is None:
        return None
    safe_click(page, confirm, "Confirm unfriend")
    return "Unfriend"


def run(page: Page, config: dict[str, Any], limit: int, dry_run: bool) -> bool:
    effective = min(max(limit, 1), CAP)
    if limit > CAP:
        warn(f"--limit {limit} exceeds the hard cap of {CAP}; using {effective}.")
    cleanup_cfg = config.get("cleanup", {})
    csv_path = cleanup_cfg.get("logs", {}).get("friends", "./logs/cleanup_friends.csv")
    whitelist_path = cleanup_cfg.get("whitelist_friends", "./keep_friends.txt")
    protected = load_whitelist(whitelist_path, required=not dry_run)
    processed: set[str] = set()
    attempted = 0
    base_row = {
        "timestamp": timestamp(),
        "friend_name": "",
        "profile_url": "",
        "decision": "",
        "status": "",
        "selector": "",
        "notes": "",
    }

    console.print(f"[bold]Friend cleanup[/bold] — {'DRY RUN (no changes)' if dry_run else 'LIVE'} — max {effective} friend(s)")
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        check_safety(page, "friends")

        while attempted < effective:
            check_safety(page, "friends")
            page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
            button_selector, buttons = find_buttons(page)
            if buttons is None:
                warn("No 'Friends' buttons found. Verify selectors with --clean-friends --dry-run.")
                break

            picked = None
            for position in range(buttons.count()):
                button = buttons.nth(position)
                try:
                    meta = row_meta(button)
                except Exception:
                    continue
                name = friend_name(meta)
                url = meta.get("href", "")
                if "facebook.com" not in url or "/friends/" in url:
                    continue
                key = normalize(url) or normalize(name)
                if not key or key in processed:
                    continue
                picked = (button, name, url, key)
                break
            if picked is None:
                console.print("No more identifiable friends on this list.")
                break

            button, name, url, key = picked
            base_row.update({"timestamp": timestamp(), "friend_name": name, "profile_url": url, "selector": button_selector})
            is_protected = bool(protected_keys(name, url) & protected)
            base_row["decision"] = "skip_whitelisted" if is_protected else "unfriend"

            if is_protected:
                base_row["status"] = "SKIPPED"
                base_row["notes"] = "protected by keep_friends.txt"
                console.print(f"[blue]PROTECTED FRIEND[/blue] {name}")
                append_csv(csv_path, base_row, CSV_COLUMNS["friends"])
                processed.add(key)
                continue

            attempted += 1
            if dry_run:
                shot = take_screenshot(page, config, "friends", f"friend_{attempted:02d}")
                base_row.update({"status": "DRY_RUN", "notes": f"would unfriend; screenshot={shot}"})
                console.print(f"[cyan]DRY-RUN UNFRIEND[/cyan] {name} | {url}")
                append_csv(csv_path, base_row, CSV_COLUMNS["friends"])
                processed.add(key)
                continue

            safe_click(page, button, "Friends dropdown")
            pause(1.0, 2.0)
            action = unfriend(page)
            if action is None:
                base_row.update({"status": "SKIP_NO_ACTION", "notes": normalize(row_meta(button).get("text", ""))[:160]})
                append_csv(csv_path, base_row, CSV_COLUMNS["friends"])
                processed.add(key)
                continue

            page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3500)
            still_present = bool(url) and page.locator(f'a[href="{url}"]').count() > 0
            if still_present:
                base_row.update({"status": "FAILED", "selector": action, "notes": "friend still present after confirm"})
                append_csv(csv_path, base_row, CSV_COLUMNS["friends"])
                warn(f"Still friends with {name}; will not retry this run.")
            else:
                base_row.update({"status": "OK", "selector": action})
                append_csv(csv_path, base_row, CSV_COLUMNS["friends"])
                console.print(f"[green]UNFRIENDED[/green] {name}")
            processed.add(key)
            if attempted < effective:
                pause(DELAY_MIN, DELAY_MAX)
                check_safety(page, "friends")
    except SafetyStop as exc:
        alert_safety(page, config, "friends", exc, base_row)
        return False

    console.print(f"[green]Friend cleanup finished ({'dry run' if dry_run else 'live'}). Log: {csv_path}[/green]")
    return True
