from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import Page

from ..browser import first_visible, human_pause, human_type, safe_click
from ..utils import resolve_path
from ..utils.logger import console, get_logger, manual_prompt, warn
from .cleanup_common import SafetyStop, check_safety, describe

logger = get_logger(__name__)

PROFILE_URL = "https://www.facebook.com/me"
ABOUT_URL = "https://www.facebook.com/me/about"
WORK_URL = "https://www.facebook.com/me/about_work_and_education"
PRIVACY_URL = "https://www.facebook.com/settings/?tab=posts"
TIMELINE_URL = "https://www.facebook.com/settings/?tab=profile_and_tagging"
BIO_LIMIT = 101
PAUSE_MIN = 10.0
PAUSE_MAX = 20.0

STEP_ORDER = ("photo", "cover", "bio", "intro", "privacy")


def load_profile_config(path: str) -> dict[str, Any]:
    target = resolve_path(path)
    data = json.loads(target.read_text(encoding="utf-8"))
    bio = str(data.get("bio", "")).strip()
    if len(bio) > BIO_LIMIT:
        raise ValueError(f"profile.json bio is {len(bio)} chars; maximum is {BIO_LIMIT}.")
    if not bio:
        raise ValueError("profile.json bio must not be empty")
    for key in ("profile_photo", "cover_photo"):
        if not data.get(key):
            raise ValueError(f"profile.json missing {key}")
    intro = data.get("intro_details", {})
    work = intro.get("work", {})
    if not work.get("position"):
        raise ValueError("profile.json intro_details.work.position must not be empty")
    if not intro.get("current_city") or not intro.get("hometown"):
        raise ValueError("profile.json needs intro_details.current_city and intro_details.hometown")
    privacy = data.get("privacy_check", {})
    if privacy.get("future_posts") not in ("Friends", "Public"):
        raise ValueError("privacy_check.future_posts must be 'Friends' or 'Public'")
    if not privacy.get("timeline_review"):
        raise ValueError("privacy_check.timeline_review must not be empty")
    console.print(f"[green]Natural profile config validated ({target}); bio {len(bio)}/{BIO_LIMIT}.[/green]")
    return data


def verify(page: Page, config: dict[str, Any], step: str) -> Path:
    out_dir = resolve_path("./screenshots")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = out_dir / f"profile_{step}_{stamp}.png"
    page.screenshot(path=str(target), full_page=True)
    console.print(f"[green]Screenshot verification ({step}):[/green] {target}")
    logger.info("Profile step %s screenshot: %s", step, target)
    return target


def finalize(page: Page, config: dict[str, Any], step: str, dry_run: bool) -> Path:
    if not dry_run:
        human_pause(PAUSE_MIN, PAUSE_MAX)
    return verify(page, config, step)


def abort_safety(page: Page, config: dict[str, Any], step: str, exc: SafetyStop) -> None:
    console.print(f"[bold red]SAFETY STOP ({step}): {exc.reason}[/bold red]")
    shot = verify(page, config, f"{step}_SAFETY_STOP")
    console.print(f"[red]Blocker screenshot: {shot}[/red]")
    logger.error("Safety stop during profile step %s: %s", step, exc.reason)


def log_candidates(candidates: list[tuple[str, Any]]) -> None:
    for description, locator in candidates:
        try:
            if locator.count():
                console.print(f"[cyan]SELECTOR[/cyan] {description} -> {describe(locator)}")
        except Exception:
            continue


def media_candidates(page: Page, label: str) -> list[tuple[str, Any]]:
    return [
        (f'role=button[name="Update {label}"]', page.get_by_role("button", name=f"Update {label}", exact=False)),
        (f'role=button[name="Edit {label}"]', page.get_by_role("button", name=f"Edit {label}", exact=False)),
        (f'text="Update {label}"', page.get_by_text(f"Update {label}", exact=False)),
        (f'text="Edit {label}"', page.get_by_text(f"Edit {label}", exact=False)),
        (f'[aria-label*="{label}" i]', page.locator(f'[aria-label*="{label}" i]')),
    ]


def save_controls(page: Page) -> list[Any]:
    return [
        page.get_by_role("button", name="Save", exact=True),
        page.get_by_role("button", name="Save changes", exact=False),
        page.get_by_role("button", name="Done", exact=True),
    ]


def upload_media(page: Page, config: dict[str, Any], cfg: dict[str, Any], step: str, label: str, key: str, dry_run: bool) -> bool:
    path = resolve_path(cfg[key])
    page.goto(PROFILE_URL, wait_until="domcontentloaded", timeout=60000)
    check_safety(page, step)
    candidates = media_candidates(page, label)

    if not path.is_file():
        warn(f"{path} not found. Add a natural photo there and rerun --setup-profile --step {step}.")
        finalize(page, config, step, dry_run)
        return True

    if dry_run:
        console.print(f"[cyan]DRY-RUN {step.upper()}[/cyan] would upload {path}")
        log_candidates(candidates)
        finalize(page, config, step, dry_run)
        return True

    trigger = first_visible([locator for _, locator in candidates])
    if trigger is None:
        manual_prompt(f"Open the {label} editor manually in the browser, then press ENTER...")
        finalize(page, config, step, dry_run)
        return True

    with page.expect_file_chooser(timeout=10000) as chooser_info:
        safe_click(page, trigger, f"{label} editor")
    chooser_info.value.set_files(str(path))
    manual_prompt(f"Verify the {label} crop looks natural, then press ENTER to save.")
    save = first_visible(save_controls(page))
    if save:
        safe_click(page, save, f"Save {label}")
    else:
        manual_prompt(f"Click Save for the {label} manually, then press ENTER...")
    finalize(page, config, step, dry_run)
    return True


def run_photo(page: Page, config: dict[str, Any], cfg: dict[str, Any], dry_run: bool) -> bool:
    return upload_media(page, config, cfg, "photo", "profile picture", "profile_photo", dry_run)


def run_cover(page: Page, config: dict[str, Any], cfg: dict[str, Any], dry_run: bool) -> bool:
    return upload_media(page, config, cfg, "cover", "cover photo", "cover_photo", dry_run)


def bio_field(page: Page) -> Any:
    return first_visible(
        [
            page.get_by_role("textbox", name="Bio", exact=False),
            page.get_by_placeholder("Bio", exact=False),
            page.locator('textarea[aria-label*="Bio" i]'),
            page.locator("textarea"),
        ]
    )


def run_bio(page: Page, config: dict[str, Any], cfg: dict[str, Any], dry_run: bool) -> bool:
    bio = str(cfg["bio"]).strip()
    page.goto(PROFILE_URL, wait_until="domcontentloaded", timeout=60000)
    check_safety(page, "bio")
    page.wait_for_timeout(5000)
    try:
        page.locator('[aria-label="Edit profile"]').first.wait_for(state="visible", timeout=20000)
    except Exception:
        warn("Edit profile control did not appear within 20s.")
    triggers = [
        ('[aria-label*="Edit bio" i]', page.locator('[aria-label*="Edit bio" i]')),
        ("role=button[name='Edit bio']", page.get_by_role("button", name="Edit bio", exact=False)),
        ("text='Edit bio'", page.get_by_text("Edit bio", exact=False)),
        ('[aria-label="Edit profile"]', page.locator('[aria-label="Edit profile"]')),
        ("role=link[name='Edit profile']", page.get_by_role("link", name="Edit profile", exact=False)),
    ]

    if dry_run:
        console.print(f"[cyan]DRY-RUN BIO[/cyan] would type ({len(bio)} chars): {bio}")
        log_candidates(triggers)
        finalize(page, config, "bio", dry_run)
        return True

    trigger = first_visible([locator for _, locator in triggers])
    if trigger is None:
        warn("No Edit profile / Edit bio control found.")
        finalize(page, config, "bio", dry_run)
        return False

    safe_click(page, trigger, "Edit profile")
    human_pause(1.0, 2.0)

    field = bio_field(page)
    if field is None:
        bio_trigger = first_visible(
            [
                page.locator('[aria-label*="Edit bio" i]'),
                page.get_by_role("button", name="Edit bio", exact=False),
                page.get_by_text("Edit bio", exact=False),
            ]
        )
        if bio_trigger is None:
            warn("Edit bio control not found after opening Edit profile.")
            finalize(page, config, "bio", dry_run)
            return False
        safe_click(page, bio_trigger, "Edit bio")
        human_pause(1.0, 2.0)
        field = bio_field(page)

    if field is None:
        warn("Bio text field not found.")
        finalize(page, config, "bio", dry_run)
        return False

    human_type(field, bio)
    save = first_visible(save_controls(page))
    if save:
        safe_click(page, save, "Save bio")
    else:
        manual_prompt("Click Save for the bio manually, then press ENTER...")
    finalize(page, config, "bio", dry_run)
    return True


def hide_public_details(page: Page, details: dict[str, Any], dry_run: bool) -> None:
    for label in details.get("hide_from_public", []):
        triggers = page.locator(f'[aria-label*="Edit audience for {label}" i]')
        if dry_run:
            log_candidates([(f"audience {label}", triggers)])
            continue
        if not triggers.count():
            warn(f"No visible control for {label}; set its audience to Only Me manually.")
            continue
        for index in range(triggers.count()):
            trigger = triggers.nth(index)
            current = trigger.get_attribute("aria-label") or ""
            if "only me" in current.lower():
                continue
            safe_click(page, trigger, f"{label} audience")
            page.wait_for_timeout(1200)
            radios = page.get_by_role("radio")
            if radios.count() <= 4:
                warn(f"Only Me option not found for {label}; set it manually.")
                continue
            radios.nth(4).click(timeout=10000)
            save = page.locator('[aria-label*="save" i]').last
            if save.count():
                safe_click(page, save, f"Only Me for {label}")
            else:
                warn(f"Save control not found for {label}; check it manually.")
            page.wait_for_timeout(2500)


def fill_intro_details(page: Page, details: dict[str, Any], dry_run: bool) -> None:
    for label, value in (("Current City", details["current_city"]), ("Hometown", details["hometown"])):
        candidates = [
            (f'role=textbox[name*="{label}"]', page.get_by_role("textbox", name=label, exact=False)),
            (f'label="{label}"', page.get_by_label(label, exact=False)),
            (f'[aria-label*="{label}" i]', page.locator(f'[aria-label*="{label}" i]')),
        ]
        if dry_run:
            log_candidates(candidates)
            continue
        field = first_visible([locator for _, locator in candidates])
        if field is None:
            warn(f"{label} field not found; set it to {value!r} manually.")
            continue
        human_type(field, value)


def fill_work_entry(page: Page, work: dict[str, Any], dry_run: bool) -> None:
    add = first_visible(
        [
            page.get_by_role("button", name="Add workplace", exact=False),
            page.get_by_role("button", name="Add Work", exact=False),
            page.get_by_text("Add workplace", exact=False),
        ]
    )
    if dry_run:
        log_candidates([("work add", add)]) if add else None
        return
    if add is None:
        warn("Add workplace control not found; add the single work entry manually.")
        return
    safe_click(page, add, "Add workplace")
    human_pause(1.0, 2.0)
    fields = (
        ("Position", work.get("position", "")),
        ("Company", work.get("company", "")),
        ("City/Town", work.get("city", "")),
        ("Description", work.get("description", "")),
    )
    for label, value in fields:
        if not value:
            continue
        field = first_visible(
            [
                page.get_by_role("textbox", name=label, exact=False),
                page.get_by_label(label, exact=False),
                page.locator(f'[aria-label*="{label}" i]'),
            ]
        )
        if field is None:
            warn(f"{label} field not found; fill {value!r} manually.")
            continue
        human_type(field, value)
    save = first_visible(save_controls(page))
    if save:
        safe_click(page, save, "Save work entry")
    else:
        manual_prompt("Click Save for the work entry manually, then press ENTER...")


def open_about_tab(page: Page, name: str) -> bool:
    tab = page.get_by_role("tab", name=name, exact=True)
    if not tab.count():
        return False
    safe_click(page, tab.first, f"{name} tab")
    human_pause(1.0, 2.0)
    return True


def dismiss_share_prompt(page: Page) -> None:
    no = page.get_by_role("button", name="No", exact=True)
    if no.count():
        safe_click(page, no.last, "Dismiss share-on-feed prompt")
        page.wait_for_timeout(1000)


def set_location_field(page: Page, label: str, value: str, dry_run: bool) -> None:
    candidates = [
        (f'[aria-label="{label}"]', page.locator(f'[aria-label="{label}"]')),
        (f'role=button[name="{label}"]', page.get_by_role("button", name=label, exact=True)),
    ]
    if dry_run:
        log_candidates(candidates)
        return
    trigger = first_visible([locator for _, locator in candidates])
    if trigger is None:
        warn(f"{label} control not found; set it to {value!r} manually.")
        return
    safe_click(page, trigger, label)
    page.wait_for_timeout(1500)
    keyword = label.split()[-1]
    field = page.locator(f'input[aria-label*="{keyword}" i]').first
    if not field.count():
        warn(f"{label} input not found; set it to {value!r} manually.")
        return
    current = field.input_value() or ""
    if value.lower() in current.lower() or value.split(",")[0].lower() in current.lower():
        cancel = page.locator('[aria-label*="cancel" i]').first
        if cancel.count():
            safe_click(page, cancel, f"Cancel unchanged {label}")
        return
    field.fill(value.split(",")[0])
    page.wait_for_timeout(1500)
    option = page.get_by_role("option", name=re.compile(re.escape(value), re.I)).first
    if option.count():
        safe_click(page, option, f"Select {value}")
    else:
        warn(f"{value} suggestion not found for {label}; set it manually.")
        return
    save = first_visible(
        [
            page.locator('[aria-label*="save" i]'),
            page.get_by_role("button", name=re.compile("save", re.I)),
            page.get_by_text("Save", exact=True),
        ]
    )
    if save:
        safe_click(page, save, f"Save {label}")
    else:
        warn(f"Save control not found for {label}; check it manually.")


def run_intro(page: Page, config: dict[str, Any], cfg: dict[str, Any], dry_run: bool) -> bool:
    details = cfg["intro_details"]
    page.goto(ABOUT_URL, wait_until="domcontentloaded", timeout=60000)
    check_safety(page, "intro")
    page.wait_for_timeout(4000)

    if dry_run:
        log_candidates([
            ("Work tab", page.get_by_role("tab", name="Work", exact=True)),
            ("Personal details tab", page.get_by_role("tab", name="Personal details", exact=True)),
        ])
        finalize(page, config, "intro", dry_run)
        return True

    if open_about_tab(page, "Work"):
        page.wait_for_timeout(4000)
        work_done = bool(details["work"].get("position", "")) and details["work"]["position"].lower() in page.locator("body").inner_text().lower()
        if work_done:
            console.log(f"Already set: work = {details['work']['position']}")
            add = None
        else:
            add = first_visible(
            [
                page.get_by_role("button", name="Work experience", exact=True),
                page.get_by_role("button", name="Work experience", exact=False),
                page.get_by_text("Work experience", exact=True),
                page.get_by_role("button", name="Add workplace", exact=False),
                page.get_by_text("Add workplace", exact=False),
            ]
        )
        if work_done:
            pass
        elif add is None:
            warn("Work experience control not found; add the single entry manually.")
        else:
            safe_click(page, add, "Work experience")
            human_pause(1.0, 2.0)
            work = details["work"]
            for label, value in (
                ("Company", work.get("company", "")),
                ("Position", work.get("position", "")),
                ("City/Town", work.get("city", "")),
                ("Description", work.get("description", "")),
            ):
                if not value:
                    continue
                field = first_visible(
                    [
                        page.get_by_role("textbox", name=label, exact=False),
                        page.get_by_label(label, exact=False),
                        page.locator(f'[aria-label*="{label}" i]'),
                        page.locator("textarea") if label == "Description" else page.locator("input[type='search']"),
                    ]
                )
                if field is None:
                    warn(f"{label} field not found; fill {value!r} manually.")
                    continue
                human_type(field, value)
                page.wait_for_timeout(1000)
                if label in ("Company", "Position"):
                    option = first_visible(
                        [
                            page.get_by_role("option", name=re.compile(r"Add\s*[“\"]?" + re.escape(value), re.I)),
                            page.get_by_role("option", name=re.compile(re.escape(value), re.I)),
                        ]
                    )
                    if option:
                        safe_click(page, option, f"Select {label}")
                    else:
                        try:
                            field.press("Escape", timeout=2000)
                        except Exception:
                            pass
                else:
                    try:
                        field.press("Escape", timeout=2000)
                    except Exception:
                        pass
                page.wait_for_timeout(500)
            save = first_visible(save_controls(page))
            if save:
                safe_click(page, save, "Save work entry")
            else:
                manual_prompt("Click Save for the work entry manually, then press ENTER...")

    if open_about_tab(page, "Personal details"):
        page.wait_for_timeout(4000)
        set_location_field(page, "Edit current city", details["current_city"], dry_run)
        page.wait_for_timeout(2500)
        set_location_field(page, "Hometown", details["hometown"], dry_run)
        dismiss_share_prompt(page)
        page.wait_for_timeout(3000)
        hide_public_details(page, details, dry_run)

    finalize(page, config, "intro", dry_run)
    return True


AUDIENCE_INDEX = {
    "public": 0,
    "friends": 1,
    "close friends": 2,
    "only me": 5,
}


def set_audience_setting(page: Page, label: str, desired: str, dry_run: bool) -> None:
    trigger = page.get_by_role("button", name=re.compile(label, re.I)).first
    if dry_run:
        log_candidates([(label, trigger)]) if trigger.count() else log_candidates([])
        return
    if not trigger.count():
        warn(f"{label} control not found; set it to {desired} manually.")
        return
    current = (trigger.inner_text() or "").strip().replace("\n", " ")
    if desired.lower() in current.lower():
        console.log(f"Already set: {label} = {desired}")
        return
    safe_click(page, trigger, label)
    page.wait_for_timeout(1200)
    radios = page.get_by_role("radio")
    index = AUDIENCE_INDEX.get(desired.lower(), 1)
    if radios.count() <= index:
        warn(f"{desired} option not found for {label}; set it manually.")
        return
    radios.nth(index).click(timeout=10000)
    save = page.get_by_role("button", name="Save", exact=True).last
    if save.count():
        safe_click(page, save, f"Save {label}")
    else:
        warn(f"Save control not found for {label}; check it manually.")


def run_privacy(page: Page, config: dict[str, Any], cfg: dict[str, Any], dry_run: bool) -> bool:
    privacy = cfg["privacy_check"]
    page.goto(PRIVACY_URL, wait_until="domcontentloaded", timeout=60000)
    check_safety(page, "privacy")
    page.wait_for_timeout(5000)
    set_audience_setting(page, "Who can see your future posts", privacy["future_posts"], dry_run)

    page.goto(TIMELINE_URL, wait_until="domcontentloaded", timeout=60000)
    check_safety(page, "privacy")
    page.wait_for_timeout(5000)
    set_audience_setting(page, "Who can post on your profile", privacy.get("who_can_post_on_timeline", "Only Me"), dry_run)

    finalize(page, config, "privacy", dry_run)
    return True


HANDLERS = {
    "photo": run_photo,
    "cover": run_cover,
    "bio": run_bio,
    "intro": run_intro,
    "privacy": run_privacy,
}


def run(page: Page, config: dict[str, Any], step: str, dry_run: bool) -> bool:
    cfg = config["natural_profile"]
    console.print(f"[bold]Profile setup[/bold] — step={step} — {'DRY RUN (no changes)' if dry_run else 'LIVE'}")
    try:
        return HANDLERS[step](page, config, cfg, dry_run)
    except SafetyStop as exc:
        abort_safety(page, config, step, exc)
        return False
