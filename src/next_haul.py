"""Launch NextHaul Facebook from the Linux application menu."""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler

from .dashboard.next_haul import APP_ID, APP_NAME, PORT, data_directory, instance_key, serve
from .desktop import entry, open_window
from .utils import PROJECT_ROOT

URL = f"http://127.0.0.1:{PORT}"


def install():
    share = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    menu = share / "applications" / f"{APP_ID}.desktop"
    menu.parent.mkdir(parents=True, exist_ok=True)
    contents = entry(False, name=APP_NAME, module="src.next_haul", app_id=APP_ID)
    contents = contents.replace("Comment=Manage dispatch posts and scheduled tasks", "Comment=Prepare NextHaul Facebook Page posts")
    menu.write_text(contents, encoding="utf-8")
    return menu


def is_running(expected):
    try:
        with build_opener(ProxyHandler({})).open(f"{URL}/api/next-haul/instance", timeout=1) as response:
            return json.load(response).get("instance") == expected
    except (URLError, TimeoutError, OSError, ValueError, AttributeError):
        return False


def start_backend(root):
    expected = instance_key(root)
    if is_running(expected):
        return
    log = root / "backend.log"
    with log.open("ab") as output:
        process = subprocess.Popen(
            [sys.executable, "-m", "src.next_haul", "--serve"], cwd=PROJECT_ROOT,
            stdin=subprocess.DEVNULL, stdout=output, stderr=output, start_new_session=True,
        )
    for _ in range(40):
        if is_running(expected):
            return
        if process.poll() is not None:
            break
        time.sleep(0.2)
    raise RuntimeError(f"{APP_NAME} could not start. Check {log}.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--install", action="store_true", help="Add the application-menu launcher.")
    actions.add_argument("--serve", action="store_true", help="Run the local workspace server in the foreground.")
    args = parser.parse_args(argv)
    try:
        if args.install:
            print(f"Installed {install()}")
        elif args.serve:
            serve()
        else:
            root = data_directory()
            start_backend(root)
            open_window(URL, root / "workspace-browser", app_id=APP_ID)
    except (ValueError, OSError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
