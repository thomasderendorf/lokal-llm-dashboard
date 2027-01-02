from pathlib import Path
import tomllib
import unittest


class BuildPinTests(unittest.TestCase):
    def test_image_base_uses_an_immutable_python_312_digest(self):
        dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(
            dockerfile,
            r"(?m)^FROM python:3\.12\.16-slim-trixie@sha256:[0-9a-f]{64}$",
        )

    def test_package_backend_and_ci_python_match_the_pinned_build_inputs(self):
        with Path("pyproject.toml").open("rb") as project_file:
            project = tomllib.load(project_file)
        self.assertEqual(
            project["build-system"]["requires"],
            ["setuptools==75.8.0"],
        )

        workflow = Path(".github/workflows/release.yml").read_text(
            encoding="utf-8"
        )
        self.assertEqual(workflow.count('python-version: "3.12.16"'), 2)
        self.assertIn("python -m pip install .", workflow)


if __name__ == "__main__":
    unittest.main()
