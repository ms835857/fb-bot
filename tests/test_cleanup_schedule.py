import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.dashboard.__main__ import Dashboard
from src.dashboard.friend_schedule import FriendControlsUnavailable, INTERVAL


class ImmediateCleanupTest(unittest.TestCase):
    def test_immediate_batches_keep_limits_and_reset_timers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict("os.environ", {"XDG_STATE_HOME": str(root / "state")}):
                dashboard = Dashboard(root / "dispatch.sqlite3")
            with dashboard.connect() as db:
                for kind in ("friends", "groups"):
                    db.execute("INSERT INTO cleanup_scan (kind) VALUES (?)", (kind,))
                    db.execute("INSERT INTO cleanup_scan_account VALUES (?,?)", (kind, "123"))
                    for index in range(20):
                        address = self.address(kind, index)
                        db.execute("INSERT INTO cleanup_cards (kind,url,name) VALUES (?,?,?)",
                                   (kind, address, f"Candidate {index:02}"))

            browser = Mock()
            browser.pages = [Mock()]
            browser.cookies.return_value = [{"name": "c_user", "value": "123"}]
            first_started = threading.Event()
            release = threading.Event()
            changed = {"friends": [], "groups": []}

            def remove(kind, url):
                if not changed[kind] and kind == "friends":
                    first_started.set()
                    if not release.wait(3):
                        raise TimeoutError("Test worker could not start")
                changed[kind].append(url)
                return "removed"

            with patch.object(dashboard.cleanup, "keep_file", side_effect=lambda kind: root / f"keep-{kind}.txt"), \
                    patch.object(dashboard.cleanup, "config", return_value={}), \
                    patch("src.browser.get_browser_context", return_value=(Mock(), browser)), \
                    patch("src.steps.cleanup_common.pause"), \
                    patch("src.dashboard.friend_schedule.remove_friend",
                          side_effect=lambda _, url, _name: remove("friends", url)), \
                    patch("src.dashboard.friend_schedule.remove_group",
                          side_effect=lambda _, url: remove("groups", url)):
                for kind in ("friends", "groups"):
                    dashboard.cleanup.keep({"kind": kind, "url": self.address(kind, 0), "keep": True})
                friend_timer = dashboard.friend_schedule
                group_timer = dashboard.group_schedule
                friend_timer.configure({"action": "schedule"})
                scheduled_for = friend_timer.snapshot()["next_run"]
                self.assertGreater(scheduled_for, time.time())
                try:
                    friend_timer.configure({"action": "run_now"})
                    self.assertTrue(first_started.wait(2))
                    self.assertEqual(friend_timer.snapshot()["state"], "running")
                    with self.assertRaisesRegex(ValueError, "already running"):
                        group_timer.configure({"action": "run_now"})
                finally:
                    release.set()
                self.wait_for_batch(dashboard)
                group_timer.configure({"action": "run_now"})
                self.wait_for_batch(dashboard)
                for kind, timer, limit in [("friends", friend_timer, 10), ("groups", group_timer, 15)]:
                    state = timer.snapshot()
                    self.assertEqual(len(changed[kind]), limit)
                    self.assertNotIn(self.address(kind, 0), changed[kind])
                    self.assertEqual(state["removed"], limit)
                    self.assertEqual(state["pending"], 19 - limit)
                    self.assertEqual(state["state"], "active")
                    self.assertAlmostEqual(state["next_run"], time.time() + INTERVAL, delta=3)
                self.assertGreaterEqual(friend_timer.snapshot()["next_run"], scheduled_for)

    def test_unverifiable_friend_is_set_aside_and_next_friend_is_processed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict("os.environ", {"XDG_STATE_HOME": str(root / "state")}):
                dashboard = Dashboard(root / "dispatch.sqlite3")
            first, second = self.address("friends", 1), self.address("friends", 2)
            keep = self.address("friends", 0)
            cards = [{"url": address, "name": name} for address, name in
                     [(keep, "Keep"), (first, "First"), (second, "Second")]]
            browser = Mock()
            browser.pages = [Mock()]
            browser.cookies.return_value = [{"name": "c_user", "value": "123"}]
            timer = dashboard.friend_schedule
            with patch.object(dashboard.cleanup, "keep_file", return_value=root / "keep.txt"), \
                    patch.object(dashboard.cleanup, "config", return_value={}), \
                    patch("src.dashboard.cleanup_review.scan_browser", return_value=(cards, "123", len(cards))), \
                    patch("src.browser.get_browser_context", return_value=(Mock(), browser)), \
                    patch("src.steps.cleanup_common.pause"), \
                    patch("src.dashboard.friend_schedule.remove_friend",
                          side_effect=[FriendControlsUnavailable(), "removed"]) as remove:
                dashboard.cleanup.scan({"kind": "friends"})
                dashboard.cleanup.keep({"kind": "friends", "url": keep, "keep": True})
                timer.configure({"action": "run_now"})
                self.wait_for_batch(dashboard)
                self.assertEqual([call.args[1] for call in remove.call_args_list], [first, second])
                self.assertEqual(timer.snapshot()["deferred"], 1)
                self.assertEqual(timer.snapshot()["removed"], 1)
                self.assertEqual(timer.snapshot()["state"], "done")
                with self.assertRaisesRegex(ValueError, "Scan the Friends list"):
                    timer.configure({"action": "run_now"})
                cards.pop()
                dashboard.cleanup.scan({"kind": "friends"})
                self.assertEqual(timer.snapshot()["deferred"], 0)
                self.assertEqual(timer.snapshot()["pending"], 1)

    def test_group_cleanup_with_empty_keep_list_requires_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict("os.environ", {"XDG_STATE_HOME": str(root / "state")}):
                dashboard = Dashboard(root / "dispatch.sqlite3")
            with dashboard.connect() as db:
                db.execute("INSERT INTO cleanup_scan (kind) VALUES ('groups')")
                db.execute("INSERT INTO cleanup_scan_account VALUES ('groups','123')")
                db.execute("INSERT INTO cleanup_cards (kind,url,name) VALUES ('groups',?,'Group')",
                           (self.address("groups", 1),))
            timer = dashboard.group_schedule
            with patch.object(dashboard.cleanup, "keep_file", return_value=root / "keep-groups.txt"), \
                    patch.object(timer, "run_batch", side_effect=ValueError("Unverified outcome")):
                with self.assertRaisesRegex(ValueError, "confirm that every scanned group"):
                    timer.configure({"action": "run_now"})
                with self.assertLogs("src.dashboard.friend_schedule", level="ERROR"):
                    timer.configure({"action": "run_now", "allow_empty": True})
                    self.wait_for_batch(dashboard)
                self.assertEqual(timer.snapshot()["state"], "paused")
                self.assertIsNone(timer.snapshot()["next_run"])

    def wait_for_batch(self, dashboard):
        self.assertTrue(dashboard.cleanup.browser_lock.acquire(timeout=5))
        dashboard.cleanup.browser_lock.release()

    @staticmethod
    def address(kind, index):
        prefix = "groups/" if kind == "groups" else ""
        return f"https://www.facebook.com/{prefix}candidate{index}/"


