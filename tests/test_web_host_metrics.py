import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required for UI fixture tests")
class HostMetricsUiTests(unittest.TestCase):
    def test_host_metric_fixture_rendering(self):
        test_file = Path(__file__).with_name("test_web_host_metrics.js")
        subprocess.run(["node", str(test_file)], check=True)
