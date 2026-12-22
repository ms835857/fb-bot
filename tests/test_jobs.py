import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as clock
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from src.dashboard.__main__ import Dashboard
from src.dashboard.instagram import daily_slot
from src.dashboard.jobs import Jobs


class DurableJobsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.state = patch.dict(os.environ, {"XDG_STATE_HOME": str(Path(self.temporary.name) / "state")})
        self.state.start()
        self.addCleanup(self.state.stop)
        self.path = Path(self.temporary.name) / "dispatch.sqlite3"
        self.app = Dashboard(self.path)
        self.queue = Jobs(self.app)

    def add_job(self, kind="post-drafts"):
        now = time.time() - 10
        with self.app.connect() as db:
            db.execute("""INSERT INTO jobs(kind,payload_json,state,next_run_at,idempotency_key,created_at,updated_at)
                          VALUES(?, '{}', 'queued', ?, ?, ?, ?)""", (kind, now, f"key-{kind}", now, now))

    def test_two_workers_cannot_claim_same_job(self):
        self.add_job()
        with ThreadPoolExecutor(2) as workers:
            claims = list(workers.map(lambda _: self.queue.claim(), range(2)))
        self.assertEqual(sum(job is not None for job in claims), 1)

    def test_expired_lease_reclaims_with_new_fence_and_rejects_old_worker(self):
        self.add_job()
        old = self.queue.claim()
        with self.app.connect() as db:
            db.execute("UPDATE jobs SET lease_until=0 WHERE id=?", (old["id"],))
        current = self.queue.claim()
        self.assertNotEqual(old["fence"], current["fence"])
        with self.app.connect() as db:
            self.assertEqual(self.queue.transition(db, old, "claimed", "executing"), 0)

    def test_interrupted_execution_moves_to_review_after_restart(self):
        self.add_job()
        claimed = self.queue.claim()
        with self.app.connect() as db:
            self.queue.transition(db, claimed, "claimed", "executing")
            db.execute("UPDATE jobs SET lease_until=0 WHERE id=?", (claimed["id"],))
        restarted = Jobs(Dashboard(self.path))
        self.assertIsNone(restarted.claim())
        with self.app.connect() as db:
            self.assertEqual(db.execute("SELECT state FROM jobs").fetchone()[0], "needs_review")

    def test_idempotency_key_makes_duplicate_inserts_a_noop(self):
        now = 1_900_000_000.0
        key = self.queue.identity("post-drafts", now, {"brief": "same"})
        with self.app.connect() as db:
            for _ in range(2):
                db.execute("""INSERT INTO jobs(kind,payload_json,state,next_run_at,idempotency_key,created_at,updated_at)
                              VALUES('post-drafts','{}','queued',?,?,?,?) ON CONFLICT(idempotency_key) DO NOTHING""",
                           (now, key, now, now))
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)

    def test_removed_cleanup_jobs_are_cancelled_on_restart(self):
        self.add_job("friends")
        self.add_job("groups")
        restarted = Jobs(Dashboard(self.path))
        self.assertIsNone(restarted.claim())
        with self.app.connect() as db:
            self.assertEqual([row[0] for row in db.execute(
                "SELECT state FROM jobs WHERE kind IN ('friends','groups') ORDER BY kind")],
                ["cancelled", "cancelled"])

    def test_dst_slots_fire_once_and_shift_nonexistent_time(self):
        zone = ZoneInfo("America/New_York")
        spring = daily_slot(date(2027, 3, 14), clock(2, 30), zone)
        self.assertEqual(spring.strftime("%H:%M"), "03:00")
        fall = daily_slot(date(2027, 11, 7), clock(1, 30), zone)
        self.assertEqual(fall.fold, 0)
        self.assertEqual(datetime.fromtimestamp(fall.timestamp(), zone).replace(tzinfo=None),
                         datetime(2027, 11, 7, 1, 30))


if __name__ == "__main__":
    unittest.main()
