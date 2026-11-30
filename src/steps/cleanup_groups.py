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

URL = "https://www.facebook.com/groups/joins/"
CAP = 15
DELAY_MIN = 12.0
DELAY_MAX = 25.0


def find_buttons(page: Page) -> tuple[str, Any]:
    candidates = [
        ('[aria-label="More"]', page.locator('[aria-label="More"]')),
        ('role=button[name="Joined"]', page.get_by_role("button", name="Joined", exact=True)),
        ('[aria-label*="Joined" i]', page.locator('[aria-label*="Joined" i]')),
        ('text="Joined"', page.get_by_text("Joined", exact=True)),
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
            for (let i = 0; i < 6 && node; i++) {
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
                const a = Array.from(node.querySelectorAll('a')).find(x => x.href.includes('/groups/'));
                if (a) { href = a.href; link_text = a.innerText.trim(); break; }
            }
            return { text: text.slice(0, 1000), href: href, link_text: link_text.slice(0, 200) };
        }"""
    )


def group_name(meta: dict[str, str]) -> str:
    placeholders = {"view group", "more", "you last visited"}
    lines = [normalize(line) for line in meta.get("text", "").splitlines() if normalize(line)]
    for line in lines:
        if line.lower() in placeholders or line.lower().startswith("you last visited"):
            continue
        return line[:120]
    link_text = normalize(meta.get("link_text", ""))
    if link_text and link_text.lower() not in placeholders:
        return link_text[:120]
    href = meta.get("href", "")
    return normalize(href.rstrip("/").rsplit("/", 1)[-1])[:120]


def leave_group(page: Page) -> str | None:
    option = first_visible(
        [
            page.get_by_role("menuitem", name="Leave group", exact=False),
            page.get_by_role("menuitem", name="Leave", exact=False),
            page.get_by_text("Leave group", exact=False),
        ]
    )
    if option is None:
        return None
    safe_click(page, option, "Leave group option")
    pause(1.0, 2.0)
    dialog = page.get_by_role("dialog")
    confirm = first_visible(
        [
            dialog.get_by_role("button", name="Leave", exact=False),
            page.get_by_role("button", name="Leave group", exact=False),
        ]
    )
    if confirm is None:
        return None
    safe_click(page, confirm, "Confirm leave group")
    return "Leave group"


def run(page: Page, config: dict[str, Any], limit: int, dry_run: bool) -> bool:
    effective = min(max(limit, 1), CAP)
    if limit > CAP:
        warn(f"--limit {limit} exceeds the hard cap of {CAP}; using {effective}.")
    cleanup_cfg = config.get("cleanup", {})
    csv_path = cleanup_cfg.get("logs", {}).get("groups", "./logs/cleanup_groups.csv")
    whitelist_path = cleanup_cfg.get("whitelist_groups", "./keep_groups.txt")
    protected = load_whitelist(whitelist_path, required=not dry_run)
    processed: set[str] = set()
    attempted = 0
    base_row = {
        "timestamp": timestamp(),
        "group_name": "",
        "group_url": "",
        "decision": "",
        "status": "",
        "selector": "",
        "notes": "",
    }

    console.print(f"[bold]Group cleanup[/bold] — {'DRY RUN (no changes)' if dry_run else 'LIVE'} — max {effective} group(s)")
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        check_safety(page, "groups")

        while attempted < effective:
            check_safety(page, "groups")
            page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
            button_selector, buttons = find_buttons(page)
            if buttons is None:
                warn("No 'Joined' buttons found. Verify selectors with --clean-groups --dry-run.")
                break

            picked = None
            for position in range(buttons.count()):
                button = buttons.nth(position)
                try:
                    meta = row_meta(button)
                except Exception:
                    continue
                name = group_name(meta)
                url = meta.get("href", "")
                row_text = meta.get("text", "").lower()
                if "/groups/" not in url or "you last visited" not in row_text or "requested to join" in row_text:
                    continue
                key = normalize(url) or normalize(name)
                if not key or key in processed:
                    continue
                picked = (button, name, url, key)
                break
            if picked is None:
                console.print("No more identifiable groups on this list.")
                break

            button, name, url, key = picked
            base_row.update({"timestamp": timestamp(), "group_name": name, "group_url": url, "selector": button_selector})
            is_protected = bool(protected_keys(name, url) & protected)
            base_row["decision"] = "skip_whitelisted" if is_protected else "leave"

            if is_protected:
                base_row["status"] = "SKIPPED"
                base_row["notes"] = "protected by keep_groups.txt"
                console.print(f"[blue]PROTECTED GROUP[/blue] {name}")
                append_csv(csv_path, base_row, CSV_COLUMNS["groups"])
                processed.add(key)
                continue

            attempted += 1
            if dry_run:
                shot = take_screenshot(page, config, "groups", f"group_{attempted:02d}")
                base_row.update({"status": "DRY_RUN", "notes": f"would leave; screenshot={shot}"})
                console.print(f"[cyan]DRY-RUN LEAVE[/cyan] {name} | {url}")
                append_csv(csv_path, base_row, CSV_COLUMNS["groups"])
                processed.add(key)
                continue

            safe_click(page, button, "Joined dropdown")
            pause(1.0, 2.0)
            action = leave_group(page)
            if action is None:
                base_row.update({"status": "SKIP_NO_ACTION", "notes": normalize(row_meta(button).get("text", ""))[:160]})
                append_csv(csv_path, base_row, CSV_COLUMNS["groups"])
                processed.add(key)
                continue

            page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3500)
            still_present = bool(url) and page.locator(f'a[href="{url}"]').count() > 0
            if still_present:
                base_row.update({"status": "FAILED", "selector": action, "notes": "group still present after confirm"})
                append_csv(csv_path, base_row, CSV_COLUMNS["groups"])
                warn(f"Still joined: {name}; will not retry this run.")
            else:
                base_row.update({"status": "OK", "selector": action})
                append_csv(csv_path, base_row, CSV_COLUMNS["groups"])
                console.print(f"[green]LEFT GROUP[/green] {name}")
            processed.add(key)
            if attempted < effective:
                pause(DELAY_MIN, DELAY_MAX)
                check_safety(page, "groups")
    except SafetyStop as exc:
        alert_safety(page, config, "groups", exc, base_row)
        return False

    console.print(f"[green]Group cleanup finished ({'dry run' if dry_run else 'live'}). Log: {csv_path}[/green]")
    return True
