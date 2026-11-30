import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.dashboard.__main__ import Dashboard
from src.dashboard.instagram import MetaRequestError


class AudioCatalogTest(unittest.TestCase):
    def test_retries_and_retains_last_successfully_loaded_trending_list(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_STATE_HOME": directory}):
            instagram = Dashboard(Path(directory) / "dispatch.db").instagram
            instagram.token = "test-token"
            track = {"audio_id": "123", "title": "Test music", "display_artist": "Example"}
            failure = MetaRequestError("Could not reach Meta.", retryable=True)
            with patch("src.dashboard.instagram.meta", side_effect=[failure, {"audio": [track]}]) as meta:
                live = instagram.audio_catalog({})
                self.assertEqual(meta.call_count, 2)
                self.assertEqual(live["tracks"][0]["title"], "Test music")
                self.assertNotIn("cached", live)
            with patch("src.dashboard.instagram.meta", side_effect=failure):
                cached = instagram.audio_catalog({})
                self.assertTrue(cached["cached"])
                self.assertIn("last catalog", cached["audio_status"])
                self.assertEqual(cached["tracks"], live["tracks"])
                with self.assertRaises(MetaRequestError):
                    instagram.audio_catalog({"search": "a different track"})
            permission = MetaRequestError("Meta denied audio access.")
            with patch("src.dashboard.instagram.meta", side_effect=permission) as meta:
                with self.assertRaisesRegex(MetaRequestError, "denied"):
                    instagram.audio_catalog({})
                meta.assert_called_once()
