import tempfile
import unittest
from pathlib import Path

from dashboard.agent import DiskSpool, encode_syslog
from dashboard.metrics_agent import SlotNormalizer
from dashboard.syslog import parse_syslog


class AgentTests(unittest.TestCase):
    def test_syslog_encoder_uses_octet_counting_and_preserves_line(self):
        frame = encode_syslog(
            "llm-windows-01", "llama-server", "slot 0: generating",
            "2026-12-29T09:00:00Z",
        )
        size, raw = frame.split(b" ", 1)
        self.assertEqual(int(size), len(raw))
        message = parse_syslog(raw.decode())
        self.assertEqual(message.hostname, "llm-windows-01")
        self.assertEqual(message.message, "slot 0: generating")

    def test_disk_spool_discards_oldest_at_limit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            spool = DiskSpool(Path(temp_dir) / "spool.sqlite3", max_bytes=10)
            self.assertEqual(spool.append("12345"), 0)
            self.assertEqual(spool.append("678901"), 1)
            rows = spool.batch()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][2], "678901")

    def test_slot_normalizer_maps_busy_and_idle_slots(self):
        slots = [
            {"id": 0, "is_processing": False, "n_ctx": 4096},
            {
                "id": 1,
                "is_processing": True,
                "n_ctx": 8192,
                "n_prompt_tokens": 100,
                "n_prompt_tokens_processed": 20,
                "n_prompt_tokens_cache": 10,
                "n_decoded": 0,
                "timings": {"prompt_per_second": 200.0, "predicted_per_second": 25.0},
            },
        ]
        normalizer = SlotNormalizer()
        instances = normalizer.normalize(slots, "model-name", now=1.0)
        self.assertEqual([item["state"] for item in instances], ["idle", "prefill"])
        self.assertEqual(instances[1]["model"], "model-name")
        slots[1]["n_prompt_tokens_processed"] = 40
        slots[1]["next_token"] = [{"n_decoded": 10}]
        updated = normalizer.normalize(slots, "model-name", now=3.0)
        self.assertEqual(updated[1]["state"], "generating")
        self.assertEqual(updated[1]["prompt_tokens_per_second"], 10.0)
        self.assertEqual(updated[1]["generation_tokens_per_second"], 5.0)

if __name__ == "__main__":
    unittest.main()
