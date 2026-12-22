"""Launch and register Dispatch Desktop on Linux."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from .utils import PROJECT_ROOT
from .instance import default_database, identity

DEFAULT_PORT = 8765
DATABASE = PROJECT_ROOT / "dashboard_data" / "dispatch.sqlite3"
DESKTOP_ID = "dispatch-desktop.desktop"
ICON_NAME = "dispatch-desktop"


def instance_id(database: Path) -> str:
    return identity(database)[0]


def desktop_files() -> tuple[Path, Path]:
    share = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return share / "applications" / DESKTOP_ID, config / "autostart" / DESKTOP_ID


def entry(background: bool, *, name="Dispatch Desktop", module="src.desktop", app_id=ICON_NAME) -> str:
    def quote(argument: str) -> str:
        result = argument.replace("%", "%%")
        for character in ('"', "`", "$"):
            result = result.replace(character, "\\" + character)
        return '"' + result + '"'

    command = " ".join(quote(arg) for arg in (sys.executable, "-m", module))
    folder = str(PROJECT_ROOT).replace("\\", "\\\\")
    return "\n".join((
        "[Desktop Entry]",
        "Type=Application",
        f"Name={name}{' Scheduler' if background else ''}",
        "Comment=Manage dispatch posts and scheduled tasks",
        f"Exec={command}{' --background' if background else ''}",
        f"Path={folder}",
        f"Icon={ICON_NAME}",
        "Terminal=false",
        "Categories=Office;",
        f"StartupWMClass={app_id}",
        "",
    ))


def set_autostart(enabled: bool) -> None:
    _, path = desktop_files()
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(entry(background=True), encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


def install(autostart: bool) -> Path:
    menu, _ = desktop_files()
    menu.parent.mkdir(parents=True, exist_ok=True)
    icon = menu.parent.parent / "icons" / "hicolor" / "256x256" / "apps" / f"{ICON_NAME}.png"
    icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PROJECT_ROOT / "assets" / f"{ICON_NAME}.png", icon)
    menu.write_text(entry(background=False), encoding="utf-8")
    if autostart:
        set_autostart(True)
    return menu


def running_instance(url: str) -> str | None:
    try:
        with urlopen(f"{url}/api/desktop", timeout=1) as response:
            data = json.load(response)
    except (URLError, TimeoutError, OSError, ValueError):
        return None
    return data.get("instance") if isinstance(data, dict) else None


def start_backend(port: int, database: Path) -> str:
    url = f"http://127.0.0.1:{port}"
    expected = instance_id(database)
    if running_instance(url) == expected:
        return url
    database.parent.mkdir(parents=True, exist_ok=True)
    log = database.parent / "dispatch-desktop.log"
    with log.open("ab") as output:
        process = subprocess.Popen(
            [sys.executable, "-m", "src.dashboard", "--port", str(port), "--db", str(database)],
            cwd=PROJECT_ROOT, stdin=subprocess.DEVNULL, stdout=output, stderr=output, start_new_session=True,
        )
    for _ in range(60):
        if running_instance(url) == expected:
            return url
        if process.poll() is not None:
            if running_instance(url) == expected:
                return url
            break
        time.sleep(0.2)
    raise RuntimeError(f"Dispatch Desktop could not start. Check {log}.")


def app_browser() -> str:
    for name in ("google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge-stable"):
        if browser := shutil.which(name):
            return browser
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.executable_path
    if not Path(browser).is_file():
        raise RuntimeError("Install Chromium or run playwright install chromium to open Dispatch Desktop.")
    return browser


def open_window(url: str, profile: Path, *, app_id=ICON_NAME) -> None:
    profile.mkdir(parents=True, exist_ok=True)
    with (profile.parent / "dispatch-window.log").open("ab") as output:
        browser = subprocess.Popen(
            [app_browser(), f"--app={url}", f"--user-data-dir={profile}", f"--class={app_id}",
             "--no-first-run", "--no-default-browser-check", "--disable-background-mode"],
            cwd=PROJECT_ROOT, stdin=subprocess.DEVNULL, stdout=output, stderr=output, start_new_session=True,
        )
    try:
        code = browser.wait(timeout=1.5)
    except subprocess.TimeoutExpired:
        return
    if code:
        raise RuntimeError(f"The desktop window could not open. Check {profile.parent / 'dispatch-window.log'}.")


def open_native_window(url: str, log_directory: Path) -> None:
    target = PROJECT_ROOT / "desktop-rune" / "target"
    binary = next((target / mode / "dispatch-desktop" for mode in ("release", "debug")
                   if (target / mode / "dispatch-desktop").is_file()), None)
    if binary is None:
        raise RuntimeError(
            "The optional Rune frontend has not been built. Build desktop-rune/Cargo.toml with Cargo."
        )
    log = log_directory / "dispatch-rune.log"
    with log.open("ab") as output:
        window = subprocess.Popen(
            [str(binary)], env={**os.environ, "DISPATCH_DESKTOP_ORIGIN": url},
            cwd=PROJECT_ROOT, stdin=subprocess.DEVNULL, stdout=output, stderr=output, start_new_session=True,
        )
    try:
        code = window.wait(timeout=2)
    except subprocess.TimeoutExpired:
        return
    if code:
        raise RuntimeError(f"The Rune window could not open. Check {log}.")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["restore"]:
        from .backup import restore
        parser = argparse.ArgumentParser(prog="dispatch restore")
        parser.add_argument("archive", type=Path)
        parser.add_argument("destination", type=Path)
        args = parser.parse_args(argv[1:])
        try:
            print(restore(args.archive, args.destination))
        except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    if argv[:1] == ["backup"]:
        from .backup import backup
        parser = argparse.ArgumentParser(prog="dispatch backup")
        parser.add_argument("output", type=Path)
        parser.add_argument("--db", type=Path)
        parser.add_argument("--include-secrets", action="store_true")
        args = parser.parse_args(argv[1:])
        try:
            print(backup(args.db.resolve() if args.db else default_database(DATABASE),
                         args.output, include_secrets=args.include_secrets))
        except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Add Dispatch Desktop to the desktop application menu.")
    parser.add_argument("--autostart", action="store_true", help="Start the scheduler after desktop sign-in.")
    parser.add_argument("--background", action="store_true", help="Start the backend without opening a window.")
    frontend = parser.add_mutually_exclusive_group()
    frontend.add_argument("--web", action="store_true", help="Open the React desktop window (the default).")
    frontend.add_argument("--classic", action="store_true", help="Open the classic browser dashboard.")
    frontend.add_argument("--rune", action="store_true", help="Open the optional Rune window.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--db", type=Path)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        if args.install:
            print(f"Installed {install(args.autostart)}")
        elif args.autostart:
            set_autostart(True)
        database = args.db.resolve() if args.db else default_database(DATABASE)
        url = start_backend(args.port, database)
        if not args.background:
            if args.rune:
                open_native_window(url, database.parent)
            elif args.classic:
                open_window(f"{url}/classic", database.parent / "desktop_browser")
            elif (PROJECT_ROOT / "desktop-tauri" / "dist" / "index.html").is_file():
                open_window(url, database.parent / 'workspace-browser')
            else:
                raise RuntimeError(
                    "Build the React workspace with 'npm ci' and 'npm run build' in desktop-tauri, "
                    "or use --classic to open the classic dashboard."
                )
        print(f"Dispatch Desktop · {url}")
    except (RuntimeError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
