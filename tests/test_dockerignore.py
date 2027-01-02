import fnmatch
from pathlib import Path
import unittest


def dockerignore_matches(path: str, rule: str) -> bool:
    """Match the simple Docker ignore patterns used by this repository."""
    path_parts = Path(path).as_posix().split("/")
    normalized = rule.strip("/")
    if normalized.startswith("**/"):
        suffix = normalized[3:]
        if "/" not in suffix:
            return any(fnmatch.fnmatchcase(part, suffix) for part in path_parts)
        return fnmatch.fnmatchcase(Path(path).as_posix(), normalized)
    if "/" not in normalized:
        return any(fnmatch.fnmatchcase(part, normalized) for part in path_parts)
    return any(
        fnmatch.fnmatchcase("/".join(path_parts[:index]), normalized)
        for index in range(1, len(path_parts) + 1)
    )


def is_in_build_context(path: str, rules: list[str]) -> bool:
    excluded = False
    for rule in rules:
        rule = rule.strip()
        if not rule or rule.startswith("#"):
            continue
        negated = rule.startswith("!")
        pattern = rule[1:] if negated else rule
        if dockerignore_matches(path, pattern):
            excluded = not negated
    return not excluded


class DockerIgnoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = Path(".dockerignore").read_text(encoding="utf-8").splitlines()

    def test_runtime_secrets_certificates_and_persistent_data_are_excluded(self):
        paths = (
            ".env",
            ".dev.env",
            ".env.production",
            "target.env",
            "config/targets.env.local",
            "config/.env.local",
            "config/.dev.env.local",
            "data/local.env.example",
            "logs/local.env.example",
            "secrets/local.env.example",
            "certs/local.env.example",
            "certs/server.crt",
            "certs/server.key",
            "nested/certs/ca.pem",
            "secrets/targets.env",
            "private/id_ed25519",
            "data/dashboard.sqlite3",
            "data/dashboard.sqlite3-wal",
            "nested/logs/dashboard.log",
        )
        for path in paths:
            with self.subTest(path=path):
                self.assertFalse(is_in_build_context(path, self.rules))

    def test_only_required_safe_example_and_application_files_remain_available(self):
        paths = (
            "config/targets.example.toml",
            "src/dashboard/app.py",
            "pyproject.toml",
        )
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(is_in_build_context(path, self.rules))


if __name__ == "__main__":
    unittest.main()
