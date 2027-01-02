import unittest

from scripts.validate_release_tag import is_release_tag


class ReleaseTagTests(unittest.TestCase):
    def test_accepts_versioned_semver_tags(self):
        for tag in (
            "v0.1.0",
            "v1.2.3",
            "v1.2.3-rc.1",
        ):
            with self.subTest(tag=tag):
                self.assertTrue(is_release_tag(tag))

    def test_rejects_non_semver_or_non_release_tags(self):
        for tag in (
            "1.2.3",
            "v1",
            "v1.2",
            "v01.2.3",
            "v1.02.3",
            "v1.2.03",
            "v1.2.3-01",
            "v1.2.3-",
            "v1.2.3+build.42",
            "v1.2.3 ",
            "dev-v1.2.3",
        ):
            with self.subTest(tag=tag):
                self.assertFalse(is_release_tag(tag))


if __name__ == "__main__":
    unittest.main()
