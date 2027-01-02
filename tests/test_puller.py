import logging
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dashboard.config import Settings
from dashboard.puller import (
    DISK_CACHE_METRIC,
    MetricsScheduler,
    RejectRedirectHandler,
    parse_host_disk_cache_bytes,
    parse_pull_target,
)
from dashboard.storage import Store


class PullerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.config = root / "targets.toml"
        self.store = Store(root / "db.sqlite")
        self.store.initialize()
        self.settings = replace(Settings(), targets=self.config)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, config):
        self.config.write_text(config, encoding="utf-8")

    def test_nested_model_config_and_validation(self):
        base = {"id": "host", "url": "http://host", "models": [
            {"id": "q4", "name": "Qwen4", "route_model": "Qwen 4/Chat"}]}
        parsed = parse_pull_target(base)
        self.assertEqual(parsed.models[0].route_model, "Qwen 4/Chat")
        for models in ([], [base["models"][0], base["models"][0]],
                       [{"id": "../", "name": "M", "route_model": "M"}]):
            self.assertIsNone(parse_pull_target({**base, "models": models}))

    def test_pull_requests_encode_route_selector_and_keep_source_failures_separate(self):
        self.write('[[targets]]\nid="host"\nurl="http://host"\n[[targets.models]]\nid="q4"\nname="Qwen4"\nroute_model="Qwen 4/Chat"\n')
        scheduler = MetricsScheduler(self.store, self.settings)
        def json_response(url, timeout, token=None):
            if "/slots?" in url:
                raise TimeoutError("slot timeout")
            return []
        with patch("dashboard.puller.fetch_json", side_effect=json_response), \
             patch("dashboard.puller.fetch_text", return_value=""):
            scheduler.run_once()
        self.assertEqual(self.store.source_states()["host/q4"]["slots"]["consecutive_failures"], 1)
        self.assertEqual(self.store.source_states()["host/q4"]["metrics"]["last_error"],
                         "Model-scoped metrics not verified")
        self.assertEqual(self.store.target_states()["host"]["consecutive_failures"], 0)

    def test_api_key_env_is_resolved_and_bearer_token_is_not_logged(self):
        api_key_env = "LLD_TEST_TARGET_API_KEY"
        token = "synthetic-test-token"
        requests = []

        class FakeResponse:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size=-1):
                return self.body

        class FakeOpener:
            def open(self, request, timeout):
                requests.append(request)
                body = b"[]" if "/slots?" in request.full_url else b""
                return FakeResponse(body)

        self.write(
            f'[[targets]]\nid="host"\nurl="https://target.example.invalid"\n'
            f'api_key_env="{api_key_env}"\n'
            '[[targets.models]]\nid="m"\nname="Model"\nroute_model="Model"\n'
        )
        target = parse_pull_target({
            "id": "host",
            "url": "https://target.example.invalid",
            "api_key_env": api_key_env,
            "models": [{"id": "m", "name": "Model", "route_model": "Model"}],
        })
        self.assertEqual(target.api_key_env, api_key_env)

        logger = logging.getLogger("lokal-llm-dashboard.puller")
        logged_messages = []

        class CaptureLogs(logging.Handler):
            def emit(self, record):
                logged_messages.append(record.getMessage())

        capture = CaptureLogs()
        logger.addHandler(capture)
        try:
            with patch.dict(os.environ, {api_key_env: token}), patch(
                "dashboard.puller.build_opener", return_value=FakeOpener()
            ) as build_opener:
                MetricsScheduler(self.store, self.settings).run_once()
        finally:
            logger.removeHandler(capture)

        self.assertTrue(
            len(requests) == 2
            and all(
                request.get_header("Authorization") == f"Bearer {token}"
                for request in requests
            ),
            "Bearer token was not propagated to each HTTPS pull request",
        )
        self.assertTrue(
            build_opener.call_count == 2
            and all(call.args == (RejectRedirectHandler,) for call in build_opener.call_args_list),
            "Authenticated requests did not use the redirect-rejecting opener",
        )
        self.assertFalse(
            any(token in message for message in logged_messages),
            "Bearer token appeared in puller logs",
        )

    def test_api_key_env_rejects_http_target_without_requesting_it(self):
        self.write(
            '[[targets]]\nid="host"\nurl="http://target.example.invalid"\n'
            'api_key_env="LLD_TEST_TARGET_API_KEY"\n'
            '[[targets.models]]\nid="m"\nname="Model"\nroute_model="Model"\n'
        )
        self.assertIsNone(parse_pull_target({
            "id": "host",
            "url": "http://target.example.invalid",
            "api_key_env": "LLD_TEST_TARGET_API_KEY",
            "models": [{"id": "m", "name": "Model", "route_model": "Model"}],
        }))
        with patch.dict(os.environ, {"LLD_TEST_TARGET_API_KEY": "synthetic-test-token"}), \
             patch("dashboard.puller.fetch_json") as fetch_json, \
             patch("dashboard.puller.fetch_text") as fetch_text:
            MetricsScheduler(self.store, self.settings).run_once()
        fetch_json.assert_not_called()
        fetch_text.assert_not_called()

    def test_authenticated_redirects_are_rejected_for_all_destinations(self):
        opener = build_opener(RejectRedirectHandler)
        redirect_handlers = [
            handler for handler in opener.handlers
            if isinstance(handler, HTTPRedirectHandler)
        ]
        self.assertEqual(len(redirect_handlers), 1)
        self.assertIs(type(redirect_handlers[0]), RejectRedirectHandler)
        handler = redirect_handlers[0]
        token = "synthetic-redirect-token"
        redirects = (
            ("https://target.example.invalid/slots", "https://target.example.invalid/new"),
            ("https://target.example.invalid/slots", "https://other.example.invalid/new"),
            ("https://target.example.invalid/slots", "http://target.example.invalid/new"),
        )
        for source, destination in redirects:
            with self.subTest(destination=destination):
                request = Request(source, headers={"Authorization": f"Bearer {token}"})
                self.assertIsNone(
                    handler.redirect_request(
                        request, None, 302, "Found",
                        {"Location": destination}, destination,
                    ),
                    "Authenticated redirects must never be followed",
                )

    def test_disk_cache_metric_requires_a_valid_global_gauge_sample(self):
        exposition = (
            f"# HELP {DISK_CACHE_METRIC} Size of the disk cache directory in bytes.\n"
            f"# TYPE {DISK_CACHE_METRIC} gauge\n"
            f"{DISK_CACHE_METRIC} 2048\n"
            "# TYPE llamacpp:prompt_cache_disk_load_bytes_total counter\n"
            "llamacpp:prompt_cache_disk_load_bytes_total 10\n"
        )
        self.assertEqual(parse_host_disk_cache_bytes(exposition), 2048.0)
        self.assertEqual(parse_host_disk_cache_bytes(
            f"# TYPE {DISK_CACHE_METRIC} gauge\n{DISK_CACHE_METRIC} 0\n"
        ), 0.0)
        for exposition in (
            f"{DISK_CACHE_METRIC} 2048\n",
            f"# TYPE {DISK_CACHE_METRIC} counter\n{DISK_CACHE_METRIC} 2048\n",
            f"# TYPE {DISK_CACHE_METRIC} gauge\n"
            f'{DISK_CACHE_METRIC}{{model="Qwen4"}} 2048\n',
            f"# TYPE {DISK_CACHE_METRIC} gauge\n"
            f"{DISK_CACHE_METRIC} 2048\n{DISK_CACHE_METRIC} 4096\n",
            f"# TYPE {DISK_CACHE_METRIC} gauge\n{DISK_CACHE_METRIC} NaN\n",
            f"# TYPE {DISK_CACHE_METRIC} gauge\n{DISK_CACHE_METRIC} -1\n",
        ):
            with self.subTest(exposition=exposition):
                self.assertIsNone(parse_host_disk_cache_bytes(exposition))

    def test_disk_cache_metric_is_stored_once_at_host_scope(self):
        self.write('[[targets]]\nid="host"\nurl="http://host"\n[[targets.models]]\nid="m"\nname="Model"\nroute_model="Qwen 4/Chat"\n')
        scheduler = MetricsScheduler(self.store, self.settings)
        exposition = (
            f"# TYPE {DISK_CACHE_METRIC} gauge\n{DISK_CACHE_METRIC} 2048\n"
            "# TYPE llamacpp:prompt_tokens_cached_total counter\n"
            'llamacpp:prompt_tokens_cached_total{model="Qwen4"} 99\n'
        )
        with patch("dashboard.puller.fetch_json", return_value=[]), \
             patch("dashboard.puller.fetch_text", return_value=exposition) as metrics:
            scheduler.run_once()
        self.assertEqual(metrics.call_args.args[0], "http://host/metrics?model=Qwen%204%2FChat")
        self.assertEqual(self.store.latest_metrics()[0]["target"], "host/m")
        self.assertEqual(self.store.latest_metrics()[0]["data"]["metrics"], {})
        self.assertEqual(
            self.store.host_metrics()["host"]["prompt_cache_disk_bytes"], 2048.0
        )

    def test_missing_disk_cache_gauge_clears_value(self):
        self.write('[[targets]]\nid="host"\nurl="http://host"\n[[targets.models]]\nid="m"\nname="Model"\nroute_model="Qwen4"\n')
        scheduler = MetricsScheduler(self.store, self.settings)
        with patch("dashboard.puller.fetch_json", return_value=[]), patch(
            "dashboard.puller.fetch_text",
            side_effect=[
                f"# TYPE {DISK_CACHE_METRIC} gauge\n{DISK_CACHE_METRIC} 512\n",
                "",
            ],
        ):
            scheduler.run_once()
            self.assertEqual(
                self.store.host_metrics()["host"]["prompt_cache_disk_bytes"], 512.0
            )
            scheduler.run_once()
        self.assertIsNone(
            self.store.host_metrics()["host"]["prompt_cache_disk_bytes"]
        )

    def test_health_failure_counts_toward_offline_and_preserves_old_snapshot(self):
        self.write('[[targets]]\nid="host"\nurl="http://host"\nhealth_path="/health"\n[[targets.models]]\nid="m"\nname="M"\nroute_model="M"\n')
        self.store.add_metrics("host/m", {"instances": [{"slot_id": 1}]})
        scheduler = MetricsScheduler(self.store, self.settings)
        with patch("dashboard.puller.fetch_json", side_effect=TimeoutError("offline")):
            scheduler.run_once()
            scheduler.run_once()
        self.assertEqual(self.store.target_states()["host"]["consecutive_failures"], 2)
        self.assertEqual(self.store.latest_metrics()[0]["data"]["instances"], [{"slot_id": 1}])

    def test_composite_target_model_ids_are_unique_across_targets(self):
        self.write(
            '[[targets]]\nid="host-a"\nurl="http://host-a"\n'
            '[[targets.models]]\nid="shared"\nname="Model A"\nroute_model="model-a"\n'
            '[[targets]]\nid="host-b"\nurl="http://host-b"\n'
            '[[targets.models]]\nid="shared"\nname="Model B"\nroute_model="model-b"\n'
        )
        scheduler = MetricsScheduler(self.store, self.settings)
        with patch("dashboard.puller.fetch_json", return_value=[]), patch(
            "dashboard.puller.fetch_text", return_value=""
        ):
            scheduler.run_once()

        self.assertEqual(
            {row["target"] for row in self.store.latest_metrics()},
            {"host-a/shared", "host-b/shared"},
        )

    def test_duplicate_target_and_duplicate_model_configs_are_rejected(self):
        self.write(
            '[[targets]]\nid="duplicate-host"\nurl="http://first"\n'
            '[[targets.models]]\nid="one"\nname="One"\nroute_model="one"\n'
            '[[targets]]\nid="duplicate-host"\nurl="http://second"\n'
            '[[targets.models]]\nid="two"\nname="Two"\nroute_model="two"\n'
        )
        scheduler = MetricsScheduler(self.store, self.settings)
        with patch("dashboard.puller.fetch_json", return_value=[]) as fetch_json, patch(
            "dashboard.puller.fetch_text", return_value=""
        ):
            scheduler.run_once()
        self.assertEqual(fetch_json.call_count, 1)
        self.assertEqual(
            {row["target"] for row in self.store.latest_metrics()},
            {"duplicate-host/one"},
        )

        self.write(
            '[[targets]]\nid="duplicate-model"\nurl="http://host"\n'
            '[[targets.models]]\nid="same"\nname="First"\nroute_model="first"\n'
            '[[targets.models]]\nid="same"\nname="Second"\nroute_model="second"\n'
        )
        with patch("dashboard.puller.fetch_json") as fetch_json:
            scheduler.run_once()
        fetch_json.assert_not_called()
        self.assertNotIn("duplicate-model", self.store.target_states())

    def test_health_threshold_resets_after_health_success(self):
        self.write(
            '[[targets]]\nid="host"\nurl="http://host"\nhealth_path="/health"\n'
            '[[targets.models]]\nid="m"\nname="M"\nroute_model="M"\n'
        )
        scheduler = MetricsScheduler(self.store, self.settings)
        with patch("dashboard.puller.fetch_json", side_effect=TimeoutError("offline")):
            scheduler.run_once()
        self.assertEqual(
            self.store.target_states()["host"]["consecutive_failures"], 1
        )

        def healthy_then_slots(url, timeout, token=None):
            return {} if url.endswith("/health") else []

        with patch("dashboard.puller.fetch_json", side_effect=healthy_then_slots), patch(
            "dashboard.puller.fetch_text", return_value=""
        ):
            scheduler.run_once()
        self.assertEqual(
            self.store.target_states()["host"]["consecutive_failures"], 0
        )

        with patch("dashboard.puller.fetch_json", side_effect=TimeoutError("offline")):
            scheduler.run_once()
        self.assertEqual(
            self.store.target_states()["host"]["consecutive_failures"], 1
        )

    def test_no_health_partial_source_success_resets_host_failure_threshold(self):
        self.write(
            '[[targets]]\nid="host"\nurl="http://host"\n'
            '[[targets.models]]\nid="m"\nname="M"\nroute_model="M"\n'
        )
        scheduler = MetricsScheduler(self.store, self.settings)
        with patch(
            "dashboard.puller.fetch_json",
            side_effect=[
                TimeoutError("slots failed"),
                [],
                TimeoutError("slots failed"),
            ],
        ), patch(
            "dashboard.puller.fetch_text",
            side_effect=[
                TimeoutError("metrics failed"),
                TimeoutError("metrics failed"),
                TimeoutError("metrics failed"),
            ],
        ):
            scheduler.run_once()
            self.assertEqual(
                self.store.target_states()["host"]["consecutive_failures"], 1
            )
            scheduler.run_once()
            self.assertEqual(
                self.store.target_states()["host"]["consecutive_failures"], 0
            )
            scheduler.run_once()

        self.assertEqual(
            self.store.target_states()["host"]["consecutive_failures"], 1
        )

    def test_no_health_requires_two_full_failed_cycles_across_all_models(self):
        self.write(
            '[[targets]]\nid="host"\nurl="http://host"\n'
            '[[targets.models]]\nid="one"\nname="One"\nroute_model="one"\n'
            '[[targets.models]]\nid="two"\nname="Two"\nroute_model="two"\n'
        )
        scheduler = MetricsScheduler(self.store, self.settings)
        with patch(
            "dashboard.puller.fetch_json", side_effect=TimeoutError("slots failed")
        ) as fetch_json, patch(
            "dashboard.puller.fetch_text", side_effect=TimeoutError("metrics failed")
        ) as fetch_text:
            scheduler.run_once()
            self.assertEqual(
                self.store.target_states()["host"]["consecutive_failures"], 1
            )
            self.assertEqual(fetch_json.call_count, 2)
            self.assertEqual(fetch_text.call_count, 2)
            scheduler.run_once()

        self.assertEqual(
            self.store.target_states()["host"]["consecutive_failures"], 2
        )

    def test_invalid_or_empty_target_does_not_reset_existing_failures(self):
        self.store.record_host_failure("host", "previous failure")
        self.write(
            '[[targets]]\nid="host"\nurl="http://host"\n'
        )
        scheduler = MetricsScheduler(self.store, self.settings)
        with patch("dashboard.puller.fetch_json") as fetch_json, patch(
            "dashboard.puller.fetch_text"
        ) as fetch_text:
            scheduler.run_once()
        fetch_json.assert_not_called()
        fetch_text.assert_not_called()
        self.assertEqual(
            self.store.target_states()["host"]["consecutive_failures"], 1
        )

    def test_empty_and_unsafe_model_config_is_not_pollable(self):
        self.assertIsNone(parse_pull_target({"id": "h", "url": "http://h", "models": []}))
        self.assertIsNone(parse_pull_target({"id": "h", "url": "http://h", "models": [
            {"id": "m", "name": "M", "route_model": "M\n&x="}]}))


if __name__ == "__main__":
    unittest.main()
