from __future__ import annotations

import logging
import re
import threading
import time
from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError as BrowserTimeout

from .cleanup_review import LISTS, canonical_url, facebook_account

INTERVAL = 24 * 60 * 60
BATCH_LIMITS = {"friends": 10, "groups": 15}
PROFILE_UPDATE_TIMEOUT = 4500
FRIEND_SEARCH_TIMEOUT = 7000
logger = logging.getLogger(__name__)


class FriendVerificationError(ValueError):
    pass


class FriendControlsUnavailable(FriendVerificationError):
    """This profile could not be verified before any removal was attempted."""


class CleanupSchedule:
    def __init__(self, database, kind):
        self.database = database
        self.review = database.cleanup
        self.kind = kind
        self.batch = BATCH_LIMITS[kind]
        prefix = kind[:-1]
        self.timer = f"{prefix}_schedule"
        self.queue = f"{prefix}_cleanup_queue"
        self.account = f"{prefix}_cleanup_account"
        with database.connect() as db:
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS {self.timer} (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    state TEXT NOT NULL, next_run REAL, note TEXT NOT NULL,
                    allow_no_keeps INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS {self.queue} (
                    url TEXT PRIMARY KEY, name TEXT NOT NULL, status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {self.account} (
                    id INTEGER PRIMARY KEY CHECK (id = 1), account TEXT NOT NULL
                );
            """)
            if not any(row[1] == "allow_no_keeps" for row in db.execute(f"PRAGMA table_info({self.timer})")):
                db.execute(f"ALTER TABLE {self.timer} ADD COLUMN allow_no_keeps INTEGER NOT NULL DEFAULT 0")
            db.execute(f"INSERT OR IGNORE INTO {self.timer} (id,state,next_run,note) VALUES (1,'paused',NULL,'')")
            db.execute(f"""
                UPDATE {self.timer} SET state='paused', next_run=NULL,
                    note='The previous run was interrupted. Review the list before resuming.'
                WHERE state='running'
            """)

    def snapshot(self):
        with self.database.connect() as db:
            state = dict(db.execute(f"SELECT state, next_run, note FROM {self.timer}").fetchone())
            totals = dict(db.execute(f"SELECT status, COUNT(*) FROM {self.queue} GROUP BY status").fetchall())
            scan = db.execute("SELECT reported_total,scanned_total FROM cleanup_scan WHERE kind=?", (self.kind,)).fetchone()
        if scan and scan["reported_total"] is not None and scan["reported_total"] != scan["scanned_total"]:
            state["note"] = (f"{state['note']} At last scan Facebook reported {scan['reported_total']} friends "
                             f"and exposed {scan['scanned_total']} scannable entries.").strip()
        return {**state, "pending": totals.get("pending", 0), "removed": totals.get("removed", 0),
                "deferred": totals.get("deferred", 0), "batch": self.batch, "hours": INTERVAL // 3600}

    def prepare_queue(self, db, allow_empty):
        snapshot = self.review.snapshot(self.kind)
        saved = snapshot["saved_selections"]
        if self.kind == "friends" and not saved:
            raise ValueError("Mark the friends you want to keep before scheduling cleanup.")
        if self.kind == "groups" and not (saved or snapshot["existing_keeps"] or allow_empty):
            raise ValueError("Mark groups to keep or confirm that every scanned group is eligible.")
        account = db.execute("SELECT account FROM cleanup_scan_account WHERE kind=?", (self.kind,)).fetchone()
        if not account:
            raise ValueError(f"Scan {self.kind} before starting cleanup.")
        previous = db.execute(f"SELECT account FROM {self.account}").fetchone()
        if previous and previous[0] != account[0]:
            raise ValueError("This cleanup queue belongs to another Facebook account.")
        db.execute(f"INSERT OR IGNORE INTO {self.account} VALUES (1, ?)", (account[0],))
        db.execute(f"DELETE FROM {self.queue} WHERE status IN ('pending', 'kept')")
        db.executemany(f"""
            INSERT OR IGNORE INTO {self.queue} VALUES (?, ?, 'pending')
        """, ((card["url"], card["name"]) for card in snapshot["cards"] if not card["kept"]))
        if not db.execute(f"SELECT 1 FROM {self.queue} WHERE status='pending'").fetchone():
            if db.execute(f"SELECT 1 FROM {self.queue} WHERE status='deferred'").fetchone():
                raise ValueError("Scan the Friends list again to review profiles that were set aside.")
            raise ValueError(f"There are no eligible {self.kind} in the reviewed list.")
        db.execute(f"UPDATE {self.timer} SET allow_no_keeps=?",
                   (self.kind == "groups" and bool(allow_empty) and not (saved or snapshot["existing_keeps"]),))

    def configure(self, data):
        action = data.get("action")
        if action == "pause":
            with self.database.connect() as db:
                db.execute(f"UPDATE {self.timer} SET state='paused', next_run=NULL, note='Paused from Dispatch Desktop.'")
            return
        if action not in ("schedule", "run_now"):
            raise ValueError("Choose Schedule, Pause or Run now.")
        if not self.review.browser_lock.acquire(blocking=False):
            raise ValueError("A Facebook scan or cleanup batch is already running.")
        worker_started = False
        try:
            with self.database.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                state = db.execute(f"SELECT state FROM {self.timer}").fetchone()[0]
                if state == "running":
                    raise ValueError("This cleanup batch is already running.")
                if state != "active":
                    self.prepare_queue(db, allow_empty=data.get("allow_empty") is True)
                if action == "run_now":
                    db.execute(f"UPDATE {self.timer} SET state='running', next_run=NULL, note=''")
                elif state != "active":
                    db.execute(f"UPDATE {self.timer} SET state='active', next_run=?, note=''", (time.time() + INTERVAL,))
            if action == "run_now":
                try:
                    threading.Thread(target=self.finish_batch, name=f"cleanup-now-{self.kind}", daemon=True).start()
                except RuntimeError:
                    with self.database.connect() as db:
                        db.execute(f"UPDATE {self.timer} SET state='paused', note='Could not start the cleanup worker.'")
                    raise ValueError("Could not start the cleanup worker. Try again.") from None
                worker_started = True
        finally:
            if not worker_started:
                self.review.browser_lock.release()

    def run_due(self):
        if not self.review.browser_lock.acquire(blocking=False):
            return
        claimed = False
        try:
            with self.database.connect() as db:
                claim = db.execute(f"""
                    UPDATE {self.timer} SET state='running'
                    WHERE state='active' AND next_run <= ?
                """, (time.time(),))
            claimed = claim.rowcount == 1
        finally:
            if not claimed:
                self.review.browser_lock.release()
        if claimed:
            self.finish_batch()

    def finish_batch(self):
        from ..steps.cleanup_common import SafetyStop

        try:
            try:
                changed = self.run_batch()
            except Exception as error:
                logger.exception("Could not verify Facebook %s cleanup", self.kind)
                if isinstance(error, SafetyStop):
                    note = "Facebook showed a checkpoint or restriction. Review the saved session before resuming."
                elif isinstance(error, FriendVerificationError):
                    note = str(error)
                else:
                    note = "Could not verify a Facebook change. Check the account before resuming."
                with self.database.connect() as db:
                    db.execute(f"""
                        UPDATE {self.timer} SET state='paused', next_run=NULL,
                            note=?
                        WHERE state='running'
                    """, (note,))
            else:
                with self.database.connect() as db:
                    pending = db.execute(f"SELECT 1 FROM {self.queue} WHERE status='pending'").fetchone()
                    deferred = db.execute(f"SELECT COUNT(*) FROM {self.queue} WHERE status='deferred'").fetchone()[0]
                    note = f"Last batch: {changed} confirmed removals."
                    if deferred:
                        note += f" {deferred} set aside for review. Scan the Friends list again to retry profiles Facebook still lists."
                    db.execute(f"""
                        UPDATE {self.timer} SET state=?, next_run=?, note=?
                        WHERE state='running'
                    """, ("active" if pending else "done", time.time() + INTERVAL if pending else None,
                          note))
        finally:
            self.review.browser_lock.release()

    def run_batch(self):
        from ..browser import get_browser_context
        from ..steps.cleanup_common import load_whitelist, protected_keys
        from ..steps.cleanup_common import pause

        config = self.review.config()
        with self.database.connect() as db:
            account = db.execute(f"SELECT account FROM {self.account}").fetchone()
            rows = db.execute(f"""
                SELECT name, url FROM {self.queue} WHERE status='pending' ORDER BY name,url LIMIT ?
            """, (self.batch,)).fetchall()
        if not rows:
            return 0
        playwright, context = get_browser_context(config)
        removed = 0
        try:
            if not account or facebook_account(context) != account[0]:
                raise ValueError("The saved Facebook account does not match the reviewed list.")
            page = context.pages[0] if context.pages else context.new_page()
            for index, row in enumerate(rows):
                if index:
                    pause(12, 25)
                with self.review.keep_lock:
                    with self.database.connect() as db:
                        timer = db.execute(f"SELECT state,allow_no_keeps FROM {self.timer}").fetchone()
                    if timer["state"] != "running":
                        return removed
                    path = self.review.keep_file(self.kind)
                    _, selected = self.review.read_file(path)
                    if self.kind == "friends" and not selected:
                        raise ValueError("No dashboard Keep selections remain.")
                    if facebook_account(context) != account[0]:
                        raise ValueError("The saved Facebook account changed.")
                    protected = load_whitelist(str(path), required=not timer["allow_no_keeps"])
                    if protected_keys(row["name"], row["url"]) & protected:
                        status = "kept"
                    elif self.kind == "friends":
                        try:
                            status = remove_friend(page, row["url"], row["name"])
                        except FriendControlsUnavailable:
                            if facebook_account(context) != account[0]:
                                raise ValueError("The saved Facebook account changed.") from None
                            logger.info("Set aside a friend whose profile controls could not be verified.")
                            status = "deferred"
                    else:
                        status = remove_group(page, row["url"])
                    with self.database.connect() as db:
                        db.execute(f"UPDATE {self.queue} SET status=? WHERE url=?", (status, row["url"]))
                        if status in ("removed", "already_removed"):
                            db.execute("DELETE FROM cleanup_cards WHERE kind=? AND url=?", (self.kind, row["url"]))
                    removed += status == "removed"
        finally:
            try:
                context.close()
            finally:
                playwright.stop()
        return removed


def friend_controls(page):
    main = page.get_by_role("main")
    return (
        main.get_by_role("button", name=re.compile(r"^friends$", re.I)),
        main.get_by_role("button", name=re.compile(r"^(add friend|friend request sent|cancel request)$", re.I)),
    )


def verify_friend_profile(page, url):
    from ..steps.cleanup_common import check_safety

    check_safety(page, "friends")
    if canonical_url(page.url, "friends") != url:
        raise FriendVerificationError("Facebook opened a different profile. Review the saved Friends list before resuming.")


def absent_from_friends_list(page, url, name):
    from ..steps.cleanup_common import check_safety

    verify_friend_profile(page, url)
    # Facebook also displays profile names as plain text or buttons in the main area.
    reviewed_name = page.get_by_role("main").get_by_text(name, exact=True).filter(visible=True)
    try:
        reviewed_name.first.wait_for(state="visible", timeout=3000)
    except BrowserTimeout:
        verify_friend_profile(page, url)
        return False
    verify_friend_profile(page, url)
    account = facebook_account(page.context)
    if account is None:
        return False
    page.goto(LISTS["friends"], wait_until="domcontentloaded", timeout=30000)
    check_safety(page, "friends")
    expected_path = urlsplit(LISTS["friends"]).path.rstrip("/")
    if urlsplit(page.url).path.rstrip("/") != expected_path:
        return False
    search = page.get_by_role("textbox", name="Search through your friends list", exact=True)
    empty = page.get_by_text("No friends to show", exact=True)
    try:
        search.fill(name, timeout=5000)
        empty.first.wait_for(state="visible", timeout=FRIEND_SEARCH_TIMEOUT)
    except BrowserTimeout:
        check_safety(page, "friends")
        return False

    # Verify the empty state remains after the list has had time to settle.
    page.wait_for_timeout(750)
    check_safety(page, "friends")
    actual = urlsplit(page.url)
    visible_links = page.locator("a[href]").evaluate_all(
        "(links) => links.filter(link => link.getClientRects().length).map(link => link.href)"
    )
    return (
        actual.scheme == "https"
        and actual.hostname in ("www.facebook.com", "facebook.com", "m.facebook.com")
        and actual.path.rstrip("/") == expected_path
        and facebook_account(page.context) == account
        and search.input_value(timeout=3000) == name
        and empty.first.is_visible()
        and not any(canonical_url(link, "friends") == url for link in visible_links)
    )


def unfriend_option(page, friend_name=None):
    names = {friend_name, friend_name.split()[0]} if friend_name else set()
    labels = ["Unfriend", *(f"Unfriend {name}" for name in sorted(names))]
    match = re.compile("^(?:" + "|".join(map(re.escape, labels)) + ")$")
    roles = page.get_by_role("menuitem", name=match).or_(
        page.get_by_role("button", name=match)
    ).filter(visible=True)
    label = page.get_by_text(match).filter(visible=True)
    roles.or_(label).first.wait_for(state="visible", timeout=5000)
    option = roles if roles.count() else label
    if option.count() != 1:
        raise FriendControlsUnavailable("Facebook showed multiple Unfriend menu actions.")
    return option


def open_list_friend_menu(page, url, name, account):
    from ..steps.cleanup_common import check_safety

    page.goto(LISTS["friends"], wait_until="domcontentloaded", timeout=30000)
    check_safety(page, "friends")
    if facebook_account(page.context) != account or urlsplit(page.url).path.rstrip("/") != "/friends/list":
        raise FriendVerificationError("Facebook did not open the signed-in Friends list.")
    search = page.get_by_role("textbox", name="Search through your friends list", exact=True)
    search.fill(name, timeout=5000)
    links = page.get_by_role("link", name=name, exact=True).filter(visible=True)
    target = None
    for _ in range(8):
        for link in links.all():
            href = link.evaluate("(link) => link.href")
            if canonical_url(href, "friends") == url:
                target = link
                break
        if target is not None:
            break
        page.wait_for_timeout(650)
    if target is None:
        raise FriendControlsUnavailable("Facebook did not list an exact match for this friend.")
    menu = None
    for level in range(1, 8):
        row = target.locator("xpath=" + "/".join([".."] * level))
        controls = row.get_by_role("button", name=re.compile(r"^more(?: options)?$", re.I)).filter(visible=True)
        if controls.count() == 1:
            menu = controls
            break
        if controls.count() > 1 or row.get_by_role("textbox").count():
            break
    if menu is None:
        raise FriendControlsUnavailable("Facebook did not show a unique menu for this friend.")
    check_safety(page, "friends")
    if facebook_account(page.context) != account:
        raise FriendVerificationError("The saved Facebook account changed.")
    menu.click(timeout=5000)
    return unfriend_option(page, name)


def remove_friend(page, url, name):
    from ..steps.cleanup_common import check_safety

    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    verify_friend_profile(page, url)
    friends, nonfriend = friend_controls(page)
    try:
        friends.or_(nonfriend).first.wait_for(state="visible", timeout=8000)
    except BrowserTimeout:
        if not friends.count() and absent_from_friends_list(page, url, name):
            return "already_removed"
        raise FriendControlsUnavailable("Could not verify this profile before removal.") from None
    verify_friend_profile(page, url)
    if nonfriend.count() == 1 and nonfriend.is_visible() and friends.count() == 0:
        return "already_removed"
    if friends.count() != 1 or nonfriend.count():
        raise FriendControlsUnavailable("Facebook showed conflicting friendship controls.")
    account = facebook_account(page.context)
    try:
        friends.click(timeout=5000)
        option = unfriend_option(page)
    except (BrowserTimeout, FriendControlsUnavailable):
        verify_friend_profile(page, url)
        if not account:
            raise FriendVerificationError("The saved Facebook session is unavailable.") from None
        try:
            option = open_list_friend_menu(page, url, name, account)
        except BrowserTimeout:
            check_safety(page, "friends")
            raise FriendControlsUnavailable("Facebook did not show an Unfriend menu action.") from None
    from_friends_list = urlsplit(page.url).path.rstrip("/") == "/friends/list"
    if not from_friends_list:
        verify_friend_profile(page, url)
    option.click(timeout=5000)
    dialog = page.get_by_role("dialog").or_(page.get_by_role("alertdialog")).filter(has_text=re.compile("unfriend", re.I))
    confirm = dialog.get_by_role("button", name="Confirm", exact=True).or_(
        dialog.get_by_role("button", name="Unfriend", exact=True)
    )
    confirm.click(timeout=5000)
    if from_friends_list:
        check_safety(page, "friends")
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
    verify_friend_profile(page, url)
    try:
        nonfriend.first.wait_for(state="visible", timeout=PROFILE_UPDATE_TIMEOUT)
    except BrowserTimeout:
        verify_friend_profile(page, url)
        page.reload(wait_until="domcontentloaded", timeout=30000)
        verify_friend_profile(page, url)
        try:
            friends.or_(nonfriend).first.wait_for(state="visible", timeout=PROFILE_UPDATE_TIMEOUT)
        except BrowserTimeout:
            pass
    verify_friend_profile(page, url)
    if not friends.count() and nonfriend.count() == 1 and nonfriend.is_visible():
        return "removed"
    if not friends.count() and not nonfriend.count() and absent_from_friends_list(page, url, name):
        return "removed"
    raise FriendVerificationError("Facebook did not confirm the removal after rechecking. Review the Friends list before resuming.")


def remove_group(page, url):
    from ..steps.cleanup_common import check_safety

    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    check_safety(page, "groups")
    if canonical_url(page.url, "groups") != url:
        raise ValueError("Facebook navigated to an unverified group.")
    main = page.get_by_role("main")
    joined = main.get_by_role("button", name="Joined", exact=True)
    join = main.get_by_role("button", name="Join group", exact=True)
    joined.or_(join).first.wait_for(state="visible", timeout=8000)
    if join.count() == 1 and join.is_visible() and joined.count() == 0:
        return "already_removed"
    if joined.count() != 1 or join.count():
        raise ValueError("Could not verify current group membership.")
    joined.click(timeout=5000)
    menu = page.get_by_role("menuitem", name="Leave group", exact=True)
    if not menu.count():
        menu = page.get_by_text("Leave group", exact=True)
    menu.click(timeout=5000)
    dialog = page.get_by_role("dialog").or_(page.get_by_role("alertdialog"))
    confirm = dialog.get_by_role("button", name=re.compile(r"^leave(?: group)?$", re.I))
    confirm.click(timeout=5000)
    check_safety(page, "groups")
    join.wait_for(state="visible", timeout=10000)
    if joined.count() or canonical_url(page.url, "groups") != url:
        raise ValueError("Facebook did not confirm leaving the group.")
    return "removed"
