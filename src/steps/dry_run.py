from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import Locator, Page
from rich.markup import escape

from ..browser import human_pause
from ..utils import resolve_path
from ..utils.logger import console, get_logger, warn

logger = get_logger(__name__)

PROFILE_URL = "https://www.facebook.com/me"
ABOUT_URL = "https://www.facebook.com/me/about_work_and_education"


@dataclass(frozen=True)
class Probe:
    key: str
    selector: str
    build: Callable[[Page], Locator]


@dataclass(frozen=True)
class PageGroup:
    name: str
    url: str
    probes: tuple[Probe, ...]


def role_button(name: str) -> Callable[[Page], Locator]:
    return lambda page: page.get_by_role("button", name=name, exact=False)


def text_probe(value: str) -> Callable[[Page], Locator]:
    return lambda page: page.get_by_text(value, exact=False)


def label_probe(value: str) -> Callable[[Page], Locator]:
    return lambda page: page.get_by_label(value, exact=False)


def aria_probe(value: str) -> Callable[[Page], Locator]:
    return lambda page: page.locator(f'[aria-label*="{value}" i]')


def role_textbox(name: str) -> Callable[[Page], Locator]:
    return lambda page: page.get_by_role("textbox", name=name, exact=False)


GROUPS: tuple[PageGroup, ...] = (
    PageGroup(
        name="profile",
        url=PROFILE_URL,
        probes=(
            Probe(
                "profile_photo_button",
                'role=button[name="Update profile picture"]',
                role_button("Update profile picture"),
            ),
            Probe("profile_photo_button", 'role=button[name="Edit profile picture"]', role_button("Edit profile picture")),
            Probe("profile_photo_button", 'text="Update profile picture"', text_probe("Update profile picture")),
            Probe("profile_photo_button", 'text="Edit profile picture"', text_probe("Edit profile picture")),
            Probe("profile_photo_button", '[aria-label*="profile picture" i]', aria_probe("profile picture")),
            Probe(
                "cover_photo_button",
                'role=button[name="Update cover photo"]',
                role_button("Update cover photo"),
            ),
            Probe("cover_photo_button", 'role=button[name="Edit cover photo"]', role_button("Edit cover photo")),
            Probe("cover_photo_button", 'text="Update cover photo"', text_probe("Update cover photo")),
            Probe("cover_photo_button", 'text="Edit cover photo"', text_probe("Edit cover photo")),
            Probe("cover_photo_button", '[aria-label*="cover photo" i]', aria_probe("cover photo")),
            Probe("bio_edit_button", 'role=button[name="Edit bio"]', role_button("Edit bio")),
            Probe("bio_edit_button", 'role=button[name="Add bio"]', role_button("Add bio")),
            Probe("bio_edit_button", 'text="Edit bio"', text_probe("Edit bio")),
            Probe("bio_edit_button", 'text="Add bio"', text_probe("Add bio")),
            Probe("intro_edit_button", 'role=button[name="Edit intro"]', role_button("Edit intro")),
            Probe("intro_edit_button", 'text="Edit intro"', text_probe("Edit intro")),
        ),
    ),
    PageGroup(
        name="work_and_about",
        url=ABOUT_URL,
        probes=(
            Probe("work_add_button", 'role=button[name="Add workplace"]', role_button("Add workplace")),
            Probe("work_add_button", 'role=button[name="Add Work"]', role_button("Add Work")),
            Probe("work_add_button", 'text="Add workplace"', text_probe("Add workplace")),
            Probe("position_field", 'role=textbox[name="Position"]', role_textbox("Position")),
            Probe("position_field", 'label="Position"', label_probe("Position")),
            Probe("position_field", 'label="Job title"', label_probe("Job title")),
            Probe("company_field", 'role=textbox[name="Company"]', role_textbox("Company")),
            Probe("company_field", 'label="Company"', label_probe("Company")),
            Probe("city_field", 'label="City/Town"', label_probe("City/Town")),
            Probe("city_field", 'label="City"', label_probe("City")),
            Probe("description_field", 'label="Description"', label_probe("Description")),
            Probe("audience_selector", 'role=button[name="Public"]', role_button("Public")),
            Probe("audience_selector", '[aria-label*="Audience" i]', aria_probe("Audience")),
            Probe("audience_selector", '[aria-label*="Globe" i]', aria_probe("Globe")),
            Probe("save_button", 'role=button[name="Save"]', role_button("Save")),
        ),
    ),
)


def inspect_probe(page: Page, probe: Probe) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "key": probe.key,
        "selector": probe.selector,
        "count": 0,
        "visible": False,
        "attributes": {},
    }
    try:
        locator = probe.build(page)
        entry["count"] = locator.count()
        if entry["count"]:
            first = locator.first
            entry["visible"] = bool(first.is_visible())
            for attribute in ("aria-label", "data-testid", "role", "placeholder"):
                value = first.get_attribute(attribute)
                if value:
                    entry["attributes"][attribute] = value
            entry["attributes"]["tag"] = first.evaluate("(el) => el.tagName.toLowerCase()")
            entry["attributes"]["text"] = (first.inner_text() or "")[:120].replace("\n", " ")
            entry["attributes"]["html"] = first.evaluate("(el) => el.outerHTML")[:300]
    except Exception as exc:
        entry["error"] = f"{type(exc).__name__}: {exc}"

    status = "FOUND" if entry["count"] else "MISSING"
    console.print(
        f"[green]{status}[/green] {probe.key}: [cyan]{escape(probe.selector)}[/cyan] "
        f"(matches={entry['count']}, visible={entry['visible']})"
    )
    logger.info("dry-run probe %s (%s): %s", probe.key, probe.selector, status)
    return entry


def run(page: Page, config: dict[str, Any]) -> bool:
    delays = config["delays"]
    out_dir = resolve_path("./screenshots")
    out_dir.mkdir(parents=True, exist_ok=True)

    console.print("[bold yellow]DRY RUN — read only: no clicks, no uploads, no saves.[/bold yellow]")
    from .auth_check import is_logged_in

    report: dict[str, Any] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "persistent_profile_dir": str(resolve_path(config["browser"]["user_data_dir"])),
        "logged_in": is_logged_in(page) if page.url.startswith("https://www.facebook.com") else False,
        "screenshot_dir": str(out_dir),
        "groups": [],
    }

    if not report["logged_in"]:
        warn("Session not detected yet. Run '--step auth' first, or complete login in the browser window.")

    counter = 0
    for group in GROUPS:
        logger.info("Dry-run opening %s", group.url)
        page.goto(group.url, wait_until="domcontentloaded", timeout=60000)
        human_pause(delays["min_action_sec"], delays["max_action_sec"])

        counter += 1
        page_path = out_dir / f"{counter:02d}_{group.name}_page.png"
        page.screenshot(path=str(page_path), full_page=True)

        group_report: dict[str, Any] = {
            "name": group.name,
            "url": page.url,
            "page_screenshot": str(page_path),
            "probes": [],
        }
        for probe in group.probes:
            entry = inspect_probe(page, probe)
            counter += 1
            shot = out_dir / f"{counter:02d}_{probe.key}_{len(group_report['probes']) + 1:02d}.png"
            page.screenshot(path=str(shot), full_page=True)
            entry["screenshot"] = str(shot)
            group_report["probes"].append(entry)

        report["groups"].append(group_report)

    report_path = out_dir / "dry_run_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    found = sum(1 for group in report["groups"] for probe in group["probes"] if probe["count"])
    console.print(
        f"[green]Dry run complete:[/green] {found} matching selectors, "
        f"screenshots in {out_dir}, report at {report_path}"
    )
    return True
