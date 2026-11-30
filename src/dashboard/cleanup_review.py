from __future__ import annotations

import re
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlsplit

from ..utils import resolve_path

LISTS = {
    "friends": "https://www.facebook.com/friends/list",
    "groups": "https://www.facebook.com/groups/joins/",
}
KEEP_SECTION = "# Dispatch Desk selections"
PROFILE_SLUG = re.compile(r"[A-Za-z0-9_.-]+")
RESERVED = {"me", "friends", "groups", "pages", "profile.php", "watch", "marketplace", "settings", "help",
            "reels", "gaming", "notifications", "saved", "events", "search", "home.php", "l.php"}


def canonical_url(value: str, kind: str) -> str | None:
    try:
        url = urlsplit(value)
    except ValueError:
        return None
    if url.scheme != "https" or url.netloc.lower() not in {"facebook.com", "www.facebook.com", "m.facebook.com"}:
        return None
    path = url.path.strip("/")
    base = "https://www.facebook.com"
    if kind == "groups":
        if re.fullmatch(r"groups/[A-Za-z0-9_.-]+", path) and path.split("/")[1].lower() not in {"joins", "feed", "discover", "create"}:
            return f"{base}/{path}/"
    elif path == "profile.php":
        profile_id = parse_qs(url.query).get("id", [""])[0]
        if re.fullmatch(r"[0-9]+", profile_id):
            return f"{base}/profile.php?id={profile_id}"
    elif match := re.fullmatch(r"people/[^/]+/([0-9]+)", path):
        return f"{base}/profile.php?id={match[1]}"
    elif PROFILE_SLUG.fullmatch(path) and path.lower() not in RESERVED:
        return f"{base}/{path}/"
    return None


FRIEND_SCROLLER = r"""function friendListScroller(search) {
    if (!search) return null;
    for (let scope = search; scope; scope = scope.parentElement) {
        const panels = [scope, ...scope.querySelectorAll('div')];
        const list = panels.find(el => el.clientHeight > 100 &&
            /auto|scroll/.test(getComputedStyle(el).overflowY) &&
            el.querySelector('[aria-label="More options" i], [aria-label="More" i]'));
        if (list) return list;
    }
    return null;
}"""


# The closest container with a single named candidate link ties the menu to its
# own card, even when neighboring cards share the same name or list wrapper.
READ_CARDS = r"""kind => {
    """ + FRIEND_SCROLLER + r"""
    const search = kind === 'friends' && document.querySelector('input[aria-label="Search through your friends list"]');
    const main = kind === 'friends' ? friendListScroller(search) || document.body
        : document.querySelector('main, [role="main"]') || document.body;
    const menus = main.querySelectorAll('button, [role="button"], [aria-label]');
    function candidate(href) {
        const url = URL.parse(href);
        if (!url) return false;
        if (!['www.facebook.com', 'facebook.com', 'm.facebook.com'].includes(url.hostname)) return false;
        return kind === 'groups'
            ? /^\/groups\/[a-z0-9_.-]+\/?$/i.test(url.pathname)
            : (url.pathname === '/profile.php' ? /^\d+$/.test(url.searchParams.get('id') || '')
                : /^\/(?:[a-z0-9_.-]+|people\/[^/]+\/\d+)\/?$/i.test(url.pathname));
    }
    const cards = [];
    for (const menu of menus) {
        const label = (menu.getAttribute('aria-label') || menu.innerText || '').trim();
        if (menu.closest('header, [role="banner"]')) continue;
        if (!/^(?:more(?: options)?|friends|joined)$/i.test(label) || !menu.getClientRects().length) continue;
        for (let row = menu.parentElement, depth = 0; row && row !== main && depth < 7; row = row.parentElement, depth++) {
            const links = new Map();
            for (const link of row.querySelectorAll('a[href]')) {
                const name = (link.innerText || '').trim();
                if (name && !/^(?:view group|visit group|see all)$/i.test(name) && candidate(link.href)) {
                    const url = new URL(link.href);
                    const key = url.pathname.replace(/\/$/, '') +
                        (url.pathname === '/profile.php' ? '?id=' + url.searchParams.get('id') : '');
                    links.set(key, [link.href, name]);
                }
            }
            if (links.size > 1) break;
            if (links.size !== 1) continue;
            const [[url, name]] = links.values();
            if (kind === 'groups') {
                const text = row.innerText || '';
                if (/requested to join|cancel (?:join )?request/i.test(text)) break;
                if (!/^(?:joined)$/i.test(label) && !/you last visited|view group|visit group/i.test(text)) continue;
            }
            cards.push({url, name});
            break;
        }
    }
    return cards;
}"""


def facebook_account(context) -> str | None:
    return next((cookie["value"] for cookie in context.cookies([LISTS["friends"]])
                 if cookie["name"] == "c_user" and cookie["value"].isascii() and cookie["value"].isdigit()), None)


def scan_friend_cards(page):
    search = page.get_by_role("textbox", name="Search through your friends list", exact=True)
    search.wait_for(state="visible", timeout=15000)
    count = page.get_by_text(re.compile(r"^[\d,]+ friends?$", re.I))
    found = {}
    stable_bottom = 0
    bounds = None
    scroll = """search => {
        """ + FRIEND_SCROLLER + """
        const panel = friendListScroller(search);
        if (!panel) return null;
        const state = [panel.scrollTop, panel.scrollHeight, panel.clientHeight];
        panel.scrollTop = panel.scrollHeight;
        return state;
    }"""
    for _ in range(1200):
        before = len(found)
        for item in page.evaluate(READ_CARDS, "friends"):
            url = canonical_url(item["url"], "friends")
            if url:
                found[url] = {"url": url, "name": item["name"][:160]}
        labels = count.all_inner_texts()
        total = int(labels[0].split()[0].replace(",", "")) if len(labels) == 1 else None
        if total is not None and total == len(found):
            return found, total
        current = search.evaluate(scroll)
        if current is None and not found:
            if page.get_by_text("No friends to show", exact=True).first.is_visible():
                return found, total
        at_bottom = current is None or current[0] + current[2] >= current[1] - 2
        stable_bottom = stable_bottom + 1 if at_bottom and current == bounds and before == len(found) else 0
        if stable_bottom >= 8:
            break
        bounds = current
        page.wait_for_timeout(1000 if at_bottom else 140)
    if stable_bottom >= 8 and found:
        return found, total
    raise ValueError("The Friends list did not finish loading. The previous scan was kept.")


def scan_browser(kind: str, config: dict) -> tuple[list[dict], str, int | None]:
    from ..browser import get_browser_context
    from ..steps.cleanup_common import SafetyStop, check_safety
    from playwright.sync_api import Error as BrowserError

    try:
        playwright, context = get_browser_context(config)
    except BrowserError as exc:
        raise ValueError("The saved Facebook browser could not open. Close any other running bot window and try again.") from exc

    try:
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(LISTS[kind], wait_until="domcontentloaded", timeout=30000)
        check_safety(page, kind)
        account = facebook_account(context)
        if not account:
            raise ValueError("Sign in to the saved Facebook session before scanning.")
        expected_path = urlsplit(LISTS[kind]).path.rstrip("/")
        if urlsplit(page.url).path.rstrip("/") != expected_path:
            raise ValueError("Facebook did not open the expected list. Check the saved session and sign in if needed.")
        page.wait_for_timeout(2500)
        total = None
        if kind == "friends":
            try:
                found, total = scan_friend_cards(page)
            finally:
                check_safety(page, kind)
        else:
            viewport = page.viewport_size or {"width": 1366, "height": 768}
            scroll_column = 0.15 if kind == "friends" else 0.72
            page.mouse.move(viewport["width"] * scroll_column, viewport["height"] * 0.70)
            found = {}
            unchanged = 0
            for _ in range(25):
                before = len(found)
                for item in page.evaluate(READ_CARDS, kind):
                    url = canonical_url(item["url"], kind)
                    if url:
                        found[url] = {"url": url, "name": item["name"][:160]}
                unchanged = unchanged + 1 if before == len(found) else 0
                if unchanged >= 3:
                    break
                page.mouse.wheel(0, 1100)
                page.wait_for_timeout(550)
        check_safety(page, kind)
        if facebook_account(context) != account:
            raise ValueError("The saved Facebook account changed during the scan.")
        return sorted(found.values(), key=lambda item: item["name"].casefold()), account, total
    except SafetyStop as exc:
        raise ValueError("Facebook showed a checkpoint or restriction. Review the saved session before scanning again.") from exc
    except BrowserError as exc:
        raise ValueError("Facebook’s list did not load completely. Try the scan again.") from exc
    finally:
        try:
            context.close()
        finally:
            playwright.stop()


class CleanupReview:
    def __init__(self, database):
        self.database = database
        self.browser_lock = threading.Lock()
        self.keep_lock = threading.Lock()
        with database.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cleanup_cards (
                    kind TEXT NOT NULL, url TEXT NOT NULL, name TEXT NOT NULL,
                    PRIMARY KEY (kind, url)
                );
                CREATE TABLE IF NOT EXISTS cleanup_scan (
                    kind TEXT PRIMARY KEY, scanned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS cleanup_scan_account (
                    kind TEXT PRIMARY KEY, account TEXT NOT NULL
                );
            """)
            if "reported_total" not in {row[1] for row in db.execute("PRAGMA table_info(cleanup_scan)")}:
                db.execute("ALTER TABLE cleanup_scan ADD COLUMN reported_total INTEGER")
            if "scanned_total" not in {row[1] for row in db.execute("PRAGMA table_info(cleanup_scan)")}:
                db.execute("ALTER TABLE cleanup_scan ADD COLUMN scanned_total INTEGER")

    @staticmethod
    def kind(data):
        kind = data.get("kind")
        if not isinstance(kind, str) or kind not in LISTS:
            raise ValueError("Choose Friends or Groups.")
        return kind

    @staticmethod
    def config():
        # Use the same default configuration and keep files as the cleanup CLI.
        import yaml

        with resolve_path("config.yaml").open(encoding="utf-8") as handle:
            return yaml.safe_load(handle)

    def keep_file(self, kind):
        return resolve_path(self.config().get("cleanup", {}).get(f"whitelist_{kind}", f"./keep_{kind}.txt"))

    @staticmethod
    def read_file(path: Path):
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        sections = text.splitlines()
        if KEEP_SECTION not in sections:
            return text, set()
        marker = sections.index(KEEP_SECTION)
        legacy = "\n".join(sections[:marker]).rstrip("\n")
        return legacy, {line.strip() for line in sections[marker + 1:] if line.strip()}

    def snapshot(self, kind):
        from ..steps.cleanup_common import normalize, protected_keys

        with self.database.connect() as db:
            rows = db.execute("SELECT name, url FROM cleanup_cards WHERE kind=? ORDER BY name COLLATE NOCASE", (kind,)).fetchall()
            scan = db.execute("SELECT scanned_at FROM cleanup_scan WHERE kind=?", (kind,)).fetchone()
        with self.keep_lock:
            legacy, selected = self.read_file(self.keep_file(kind))
        file_entries = {normalize(line) for line in legacy.splitlines() if line.strip() and not line.lstrip().startswith("#")}
        cards = []
        for row in rows:
            keys = protected_keys(row["name"], row["url"])
            locked = bool(keys & file_entries)
            cards.append({**dict(row), "kept": locked or row["url"] in selected, "locked": locked})
        legacy_count = len(file_entries)
        return {"cards": cards, "scanned": scan is not None, "existing_keeps": legacy_count,
                "saved_selections": len(selected)}

    def scan(self, data):
        kind = self.kind(data)
        if not self.browser_lock.acquire(blocking=False):
            raise ValueError("A Facebook list scan is already running.")
        try:
            cards, account, total = scan_browser(kind, self.config())
            with self.database.connect() as db:
                db.execute("DELETE FROM cleanup_cards WHERE kind=?", (kind,))
                db.executemany("INSERT INTO cleanup_cards (kind, url, name) VALUES (?, ?, ?)",
                               ((kind, card["url"], card["name"]) for card in cards))
                if kind == "friends":
                    db.execute("""
                        UPDATE friend_cleanup_queue SET status='pending', name=(
                            SELECT name FROM cleanup_cards
                            WHERE kind='friends' AND url=friend_cleanup_queue.url
                        )
                        WHERE status IN ('deferred','removed','already_removed')
                        AND EXISTS (SELECT 1 FROM friend_cleanup_account WHERE account=?)
                        AND EXISTS (
                            SELECT 1 FROM cleanup_cards
                            WHERE kind='friends' AND url=friend_cleanup_queue.url
                        )
                    """, (account,))
                db.execute("INSERT OR REPLACE INTO cleanup_scan (kind,reported_total,scanned_total) VALUES (?,?,?)",
                           (kind, total, len(cards)))
                db.execute("INSERT OR REPLACE INTO cleanup_scan_account VALUES (?, ?)", (kind, account))
        finally:
            self.browser_lock.release()

    def keep(self, data):
        kind = self.kind(data)
        url = data.get("url")
        keep = data.get("keep")
        if not isinstance(url, str) or canonical_url(url, kind) != url or type(keep) is not bool:
            raise ValueError("Choose an entry from the scan.")
        with self.database.connect() as db:
            exists = db.execute("SELECT 1 FROM cleanup_cards WHERE kind=? AND url=?", (kind, url)).fetchone()
        if not exists:
            raise ValueError("This entry is no longer in the scan. Reload the list.")
        with self.keep_lock:
            path = self.keep_file(kind)
            legacy, selected = self.read_file(path)
            if keep:
                selected.add(url)
            else:
                selected.discard(url)
            contents = legacy.rstrip("\n")
            if selected:
                contents += ("\n\n" if contents else "") + KEEP_SECTION + "\n" + "\n".join(sorted(selected))
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as temp:
                temp.write(contents + "\n" if contents else "")
                temporary = Path(temp.name)
            try:
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
