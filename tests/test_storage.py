import os
import stat
import tempfile
import unittest
from pathlib import Path

from dashboard.storage import Store


class StorageTests(unittest.TestCase):
    def test_logs_and_latest_metrics(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = Store(Path(temp_dir) / "test.sqlite3")
            store.initialize()
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE((Path(temp_dir) / "test.sqlite3").stat().st_mode), 0o600)
            row_id = store.add_log("node-a", "llama-server", 6, "hello", "raw hello")
            self.assertGreater(row_id, 0)
            self.assertEqual(store.recent_logs()[0]["message"], "hello")
            store.add_metrics("node-a", {"schema_version": 1, "instances": []})
            self.assertEqual(store.latest_metrics()[0]["target"], "node-a")


if __name__ == "__main__":
    unittest.main()
