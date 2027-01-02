import shutil
import subprocess
import unittest
from pathlib import Path


class WebIdentityTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for browser logic tests")
    def test_same_model_name_is_scoped_to_target_and_log_host(self):
        test_file = Path(__file__).with_name("test_web_identity.js")
        subprocess.run(["node", str(test_file)], check=True)


if __name__ == "__main__":
    unittest.main()
