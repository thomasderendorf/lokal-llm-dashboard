import os
import unittest
from unittest.mock import patch

from dashboard.config import Settings


class ConfigTests(unittest.TestCase):
    def test_pull_and_ui_refresh_intervals_are_configurable(self):
        with patch.dict(os.environ, {
            "LLD_PULL_INTERVAL": "20",
            "LLD_UI_REFRESH_INTERVAL": "4",
        }, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.pull_interval, 20)
        self.assertEqual(settings.ui_refresh_interval, 4)

    def test_lpcache_url_is_loaded_for_production_without_dev_mode(self):
        with patch.dict(
            os.environ,
            {"LLD_LPCACHE_URL": "http://lpcache.example.invalid:9931"},
            clear=True,
        ):
            settings = Settings.from_env()

        self.assertFalse(settings.dev_mode)
        self.assertEqual(
            settings.lpcache_url, "http://lpcache.example.invalid:9931"
        )


if __name__ == "__main__":
    unittest.main()
