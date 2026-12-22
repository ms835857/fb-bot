import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.dashboard.__main__ import Dashboard
from src.dashboard import approvals
from src.dashboard.jobs import Jobs


class PublicationRecoveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        env = patch.dict(os.environ, {"XDG_STATE_HOME": str(root), "RUNE_CREDENTIALS": "memory"})
        env.start()
        self.addCleanup(env.stop)
        self.app = Dashboard(root / "test.sqlite")
        self.ig = self.app.instagram
        self.ig.token = "fixture"
        self.filename = "a" * 32 + ".mp4"
        with self.app.connect() as db:
            self.post_id = db.execute("""INSERT INTO ig_posts(topic,audience,script,caption,audio,media)
                                    VALUES('Topic','Service','','Caption','',?)""", (self.filename,)).lastrowid
        self.ig.edit(self.post_id, {"action":"approve","caption":"Caption"})
        self.ig.media.mkdir(exist_ok=True)
        (self.ig.media / self.filename).write_bytes(b"test")
        self.queue = Jobs(self.app)

    def enable(self):
        with self.app.connect() as db:
            db.execute("UPDATE settings SET automation_master=1")

    def test_gate_and_invalidation(self):
        with patch("src.dashboard.instagram.meta") as api:
            with self.app.connect() as db:
                post = db.execute("SELECT * FROM ig_posts WHERE id=?", (self.post_id,)).fetchone()
                with self.assertRaisesRegex(ValueError, "Master is off"):
                    approvals.gate(db, post, self.ig.account)
            self.enable()
            with self.app.connect() as db:
                db.execute("UPDATE ig_posts SET caption='Edited'")
                self.assertEqual(tuple(db.execute("SELECT approval_state,approved_at,approved_payload_hash FROM ig_posts").fetchone()),
                                 ("DRAFT", None, None))
            with self.assertRaisesRegex(ValueError, "APPROVAL_HASH_MISMATCH"):
                self.ig.publish(self.post_id)
            api.assert_not_called()

    def test_manual_dry_run_works_while_background_automation_is_off(self):
        with self.app.connect() as db:
            db.execute("UPDATE settings SET dry_run_mode=1")
        with patch("src.dashboard.instagram.meta") as api:
            self.assertEqual(self.ig.publish(self.post_id), {"dry_run": True})
            api.assert_not_called()
        with self.app.connect() as db:
            self.assertEqual(db.execute("SELECT state FROM ig_posts WHERE id=?", (self.post_id,)).fetchone()[0], "approved")
            self.assertEqual(db.execute("SELECT count(*) FROM publication_attempts").fetchone()[0], 0)

    def test_preflight_failure_preserves_daily_slot(self):
        self.enable()
        with patch("src.dashboard.instagram.meta", return_value={"data":[]}) as api:
            with self.assertRaisesRegex(ValueError, "quota"):
                self.ig.publish(self.post_id)
            self.assertEqual(api.call_count, 1)
        with self.app.connect() as db:
            self.assertIsNone(db.execute("SELECT last_day FROM ig_settings").fetchone()[0])
            self.assertEqual(db.execute("SELECT status FROM publication_attempts").fetchone()[0], "PREFLIGHT_FAILED")

    def test_held_job_survives_restart(self):
        with self.app.connect() as db:
            db.execute("""INSERT INTO jobs(kind,payload_json,state,next_run_at,idempotency_key,created_at,updated_at)
                       VALUES('instagram-publishing','{"id":1}','queued',0,'fixture',0,0)""")
        self.assertIsNone(self.queue.claim())
        self.assertEqual(self.app.snapshot()["held_publish_jobs"], 1)
        self.enable()
        app = Dashboard(self.app.path)
        self.assertEqual(Jobs(app).claim()["attempts"], 1)

    def test_timeout_resolves_container_without_caption_matching(self):
        self.enable()
        with self.app.connect() as db:
            job_id = db.execute("""INSERT INTO jobs(kind,payload_json,state,next_run_at,idempotency_key,created_at,updated_at)
                                VALUES('instagram-publishing','{"id":1}','executing',0,'fixture',0,0)""").lastrowid
        with patch("src.dashboard.instagram.meta", side_effect=[
            {"data":[{"quota_usage":0,"config":{"quota_total":10}}]}, {"id":"12"}, {"success":True},
            {"status_code":"FINISHED"}, ValueError("timeout"),
        ]) as api:
            with self.assertRaisesRegex(ValueError, "timeout"):
                self.ig.publish(self.post_id, job_id=job_id)
            self.assertEqual(api.call_count, 5)
        with self.app.connect() as db:
            self.assertEqual(tuple(db.execute("SELECT status,container_id FROM publication_attempts").fetchone()),
                             ("PUBLISH_UNCERTAIN","12"))
        with patch("src.dashboard.instagram.meta", return_value={"id":"12","status_code":"PUBLISHED"}) as api:
            self.ig.reconcile(self.post_id)
            self.assertEqual(api.call_count, 1)
        with self.app.connect() as db:
            self.assertEqual(tuple(db.execute("SELECT state,published_id,published_at FROM ig_posts").fetchone()),
                             ("published",None,None))
            self.assertEqual(db.execute("SELECT state FROM jobs").fetchone()[0], "done")
        with patch("src.dashboard.instagram.meta", side_effect=[
            {"data":[{"id":"23","permalink":"https://www.instagram.com/reel/test/"}]},
            {"id":"23","timestamp":"2026-01-01T00:00:00Z"},
        ]):
            self.ig.reconcile(self.post_id,"https://www.instagram.com/reel/test/")
        with self.app.connect() as db:
            epoch = db.execute("SELECT published_at FROM ig_posts").fetchone()[0]
            self.assertEqual(epoch, 1767225600)
            self.assertEqual([row[0]-epoch for row in db.execute("SELECT next_run_at FROM jobs WHERE kind='instagram-insights' ORDER BY next_run_at")],
                             [3600,86400,604800])
