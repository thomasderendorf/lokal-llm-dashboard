import ast
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import call, patch

SMOKE_TEST = Path(__file__).with_name("container_smoke.py")
SPEC = importlib.util.spec_from_file_location("container_smoke", SMOKE_TEST)
container_smoke = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = container_smoke
SPEC.loader.exec_module(container_smoke)


class ContainerSmokeTests(unittest.TestCase):
    def test_smoke_keeps_published_https_request_on_non_health_endpoint(self):
        tree = ast.parse(SMOKE_TEST.read_text(encoding="utf-8"))
        https_requests = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "http_json"
                and node.args
            ):
                request = ast.unparse(node.args[0])
                if "https://" in request:
                    https_requests.append((request, node))

        self.assertEqual(len(https_requests), 1)
        request, node = https_requests[0]
        self.assertIn("https_port", request)
        self.assertIn("/api/v1/config", request)
        self.assertNotIn("/healthz", request)
        self.assertTrue(
            any(keyword.arg == "context" for keyword in node.keywords),
            "HTTPS smoke request must use the explicitly configured test trust context",
        )

    def test_smoke_does_not_request_health_endpoint_through_published_port(self):
        tree = ast.parse(SMOKE_TEST.read_text(encoding="utf-8"))
        health_requests = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "http_json"
                and node.args
                and any(
                    isinstance(part, ast.Constant)
                    and isinstance(part.value, str)
                    and "/healthz" in part.value
                    for part in ast.walk(node.args[0])
                )
            ):
                health_requests.append(node.lineno)

        self.assertEqual(health_requests, [])

    def test_smoke_makes_generated_certificates_readable_for_container_user(self):
        tree = ast.parse(SMOKE_TEST.read_text(encoding="utf-8"))
        openssl_lines = []
        chmod_calls = []
        https_start_lines = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if "openssl" in ast.unparse(node):
                openssl_lines.append(node.lineno)
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "chmod"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == 0o644
            ):
                chmod_calls.append((node.lineno, ast.unparse(node.func.value)))
            if (
                isinstance(node.func, ast.Name)
                and node.func.id == "start_container"
                and any(
                    keyword.arg == "https"
                    and isinstance(keyword.value, ast.Constant)
                    and bool(keyword.value.value)
                    for keyword in node.keywords
                )
            ):
                https_start_lines.append(node.lineno)

        self.assertEqual(len(openssl_lines), 1)
        self.assertTrue(https_start_lines, "smoke test must start an HTTPS container")
        openssl_line = openssl_lines[0]
        self.assertLess(openssl_line, min(https_start_lines))
        fixed = {"cert.pem": False, "key.pem": False}
        for lineno, target in chmod_calls:
            self.assertGreater(lineno, openssl_line)
            self.assertLess(lineno, min(https_start_lines))
            for name in fixed:
                if name in target:
                    fixed[name] = True
        self.assertEqual(
            fixed,
            {"cert.pem": True, "key.pem": True},
            "cert.pem and key.pem must be made readable before the HTTPS "
            "container starts; the container user (UID 10001) cannot read "
            "openssl's default 0600 key",
        )

    def test_health_wait_uses_docker_health_state_not_published_port(self):
        with patch.object(
            container_smoke,
            "docker",
            return_value="healthy",
        ) as docker:
            container_smoke.wait_healthy("smoke-container")

        self.assertEqual(
            docker.call_args_list,
            [
                call(
                    "inspect",
                    "smoke-container",
                    "--format",
                    "{{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}",
                ),
            ],
        )


if __name__ == "__main__":
    unittest.main()
