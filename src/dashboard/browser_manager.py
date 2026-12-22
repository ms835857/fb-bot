"""Visible, independently signed-in Chromium windows for manual operation."""
from concurrent.futures import Future, TimeoutError
from pathlib import Path
from queue import Empty, Queue
import re
from threading import Lock, Thread
from urllib.parse import urlsplit

from playwright.sync_api import Error, TimeoutError as BrowserTimeout, sync_playwright


PLATFORMS = {
    "facebook": ("www.facebook.com", "/groups", "c_user"),
    "instagram": ("www.instagram.com", "/", "ds_user_id"),
}


def target_url(platform, url=None):
    if not isinstance(platform, str) or platform not in PLATFORMS:
        raise ValueError("Choose Facebook or Instagram.")
    host, default_path, _ = PLATFORMS[platform]
    if url is None:
        return f"https://{host}{default_path}"
    if not isinstance(url, str) or len(url) > 512 or re.search(r"[\x00-\x20\\]", url):
        raise ValueError("Choose a valid platform destination.")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc not in (host, host.removeprefix("www."))
            or parsed.query or parsed.fragment
            or any(part in (".", "..") for part in parsed.path.split("/"))
            or platform != "facebook"
            or not re.fullmatch(r"/groups(?:/[A-Za-z0-9_.-]+)?/?", parsed.path)):
        raise ValueError("Only Facebook group destinations can override the default page.")
    return f"https://{host}{parsed.path}"


class BrowserManager:
    def __init__(self, data_dir: Path):
        self.profiles = data_dir / "profiles"
        self._workers = {}
        self._lock = Lock()
        self._closed = False

    def status(self):
        with self._lock:
            return {platform: self._workers[platform].state if platform in self._workers else "NOT_RUNNING"
                    for platform in PLATFORMS}

    def open(self, platform, url=None):
        url = target_url(platform, url)
        with self._lock:
            if self._closed:
                raise ValueError("Dispatch is shutting down.")
            if platform not in self._workers:
                self._workers[platform] = OperatorBrowser(platform, self.profiles / f"{platform}_operator")
            worker = self._workers[platform]
            reply = Future()
            worker.commands.put((url, reply))
        try:
            return {"platform": platform, "state": reply.result(timeout=35)}
        except TimeoutError:
            raise ValueError("The browser is still opening. Check the companion status.") from None

    def close(self):
        with self._lock:
            self._closed = True
            for worker in self._workers.values():
                worker.commands.put(None)
        for worker in self._workers.values():
            worker.thread.join(timeout=2)


class OperatorBrowser:
    def __init__(self, platform, profile):
        self.profile = profile
        host, _, self.cookie = PLATFORMS[platform]
        self.origin = f"https://{host}"
        self.commands = Queue()
        self.state = "NOT_RUNNING"
        self.thread = Thread(target=self.run, name=f"{platform}-operator", daemon=True)
        self.thread.start()

    def refresh(self, context):
        if context:
            try:
                if context.pages:
                    cookies = context.cookies(self.origin)
                    self.state = "ACTIVE" if any(item["name"] == self.cookie and item["value"]
                                                 for item in cookies) else "LOGIN_REQUIRED"
                    return
            except Error:
                pass
            try:
                context.close()
            except Error:
                pass
        self.state = "NOT_RUNNING"

    def run(self):
        playwright = context = None
        try:
            while True:
                try:
                    command = self.commands.get(timeout=1)
                except Empty:
                    if self.state != "NOT_RUNNING":
                        self.refresh(context)
                    continue
                if command is None:
                    return
                url, reply = command
                try:
                    self.refresh(context)
                    created = self.state == "NOT_RUNNING"
                    if created:
                        self.profile.mkdir(mode=0o700, parents=True, exist_ok=True)
                        if playwright is None:
                            playwright = sync_playwright().start()
                        context = playwright.chromium.launch_persistent_context(
                            str(self.profile), headless=False, no_viewport=True, timeout=20000)
                    page = context.pages[0] if context.pages else context.new_page()
                    if created or page.url == "about:blank" or urlsplit(url).path not in ("/", "/groups"):
                        try:
                            page.goto(url, wait_until="domcontentloaded", timeout=10000)
                        except BrowserTimeout:
                            pass
                    page.bring_to_front()
                    self.refresh(context)
                    reply.set_result(self.state)
                except (Error, OSError):
                    self.refresh(context)
                    reply.set_exception(ValueError(
                        "Could not open Chromium. Start Dispatch from a desktop session and install Playwright Chromium."
                    ))
        finally:
            self.refresh(context)
            if context and self.state != "NOT_RUNNING":
                try:
                    context.close()
                except Error:
                    pass
            self.state = "NOT_RUNNING"
            if playwright:
                playwright.stop()
