"""Regression checks for the publishing and automation safety boundary."""

import ast
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.dashboard.__main__ import Dashboard, Handler, PROFILE


class ComplianceTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        state = Path(self.temporary.name) / "state"
        self.environment = patch.dict(os.environ, {
            "XDG_STATE_HOME": str(state),
            "RUNE_CREDENTIALS": "memory",
            "GEMINI_API_KEY": "",
            "OPENCODE_API_KEY": "",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.dashboard = Dashboard(Path(self.temporary.name) / "dispatch.sqlite3")

    def test_no_personal_profile_or_group_publish_route(self):
        """No HTTP route should expose automated personal-profile/group publishing."""
        source = Path(__file__).resolve().parents[1] / "src/dashboard/__main__.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        endpoint_literals = [
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value.startswith("/api/")
        ]
        unsafe_endpoint = re.compile(r"/(?:personal|profile|groups?)/(?:publish|post)(?:/|$)", re.I)
        self.assertFalse([path for path in endpoint_literals if unsafe_endpoint.search(path)])
        self.assertNotIn('"personal_publish"', source.read_text(encoding="utf-8"))
        self.assertNotIn('"group_publish"', source.read_text(encoding="utf-8"))

    def test_facebook_page_publisher_rejects_unapproved_draft(self):
        draft_id = self.dashboard.add_draft({"topic": "Test", "body": "Test body"})
        with self.dashboard.connect() as db:
            db.execute("UPDATE drafts SET page_id='123', destination=? WHERE id=?", (PROFILE, draft_id))
        self.dashboard.pages.connection = {"id": "123", "name": "Test Page", "token": "test-token"}
        with patch("src.dashboard.facebook_pages.meta") as meta:
            with self.assertRaisesRegex(ValueError, "Approve this post"):
                self.dashboard.pages.publish(draft_id, schedule=False)
        meta.assert_not_called()

    def test_instagram_publisher_rejects_unapproved_draft(self):
        self.dashboard.instagram.token = "test-token"
        with self.dashboard.connect() as db:
            cursor = db.execute("""
                INSERT INTO ig_posts (topic, audience, script, caption, audio, state, delivery)
                VALUES ('Test topic', 'Founders', 'Script', 'Caption', '', 'draft', 'api')
            """)
            post_id = cursor.lastrowid
        with patch.object(self.dashboard.instagram, "send_reel") as send_reel:
            with self.assertRaisesRegex(ValueError, "Approve the exact caption and media"):
                self.dashboard.instagram.publish(post_id)
        send_reel.assert_not_called()

    def test_ambiguous_page_publish_is_reviewed_without_retry(self):
        draft_id = self.dashboard.add_draft({"topic": "Test", "body": "Test body"})
        self.dashboard.pages.connection = {"id": "123", "name": "Test Page", "token": "test-token"}
        self.dashboard.update_draft(draft_id, {"action": "approve", "body": "Test body",
                                              "group": 0, "page_id": "123"})
        with self.dashboard.connect() as db:
            db.execute("UPDATE settings SET automation_master=1")
        with patch("src.dashboard.facebook_pages.meta", side_effect=ValueError("ambiguous timeout")) as meta:
            with self.assertRaisesRegex(ValueError, "could not confirm the result"):
                self.dashboard.pages.publish(draft_id, schedule=False)
        self.assertEqual(meta.call_count, 1)
        with self.dashboard.connect() as db:
            state = db.execute("SELECT status FROM drafts WHERE id=?", (draft_id,)).fetchone()[0]
        self.assertEqual(state, "page_check")

    def test_no_video_generation_api_endpoint_is_exposed(self):
        """Prompt compilation is local text generation; no vendor video API route exists."""
        source = Path(__file__).resolve().parents[1] / "src/dashboard/__main__.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        endpoint_literals = [
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value.startswith("/api/")
        ]
        self.assertFalse([path for path in endpoint_literals if re.search(r"video.*/(?:generate|render)", path, re.I)])


if __name__ == "__main__":
    unittest.main()
