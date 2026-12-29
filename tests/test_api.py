import http.client
import ipaddress
import json
import socket
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

from dashboard import app as dashboard
from dashboard.config import parse_ipv4_networks
from dashboard.storage import Store


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        targets_file = root / "targets.toml"
        targets_file.write_text(
            '[[targets]]\nid="llm-windows-01"\nname="Windows LLM Server"\n'
            'hostname="llm-windows-01.example.invalid"\nos="windows"\n',
            encoding="utf-8",
        )
        self.store = Store(root / "dashboard.sqlite3")
        self.store.initialize()
        self.settings = replace(
            dashboard.settings,
            database=root / "dashboard.sqlite3",
            targets=targets_file,
            push_token="test-token",
            allowed_ipv4_cidrs=(ipaddress.ip_network("127.0.0.1/32"),),
        )
        self.settings_patch = patch.object(dashboard, "settings", self.settings)
        self.store_patch = patch.object(dashboard, "store", self.store)
        self.settings_patch.start()
        self.store_patch.start()
        self.http_server = dashboard.ThreadingHTTPServer(
            ("127.0.0.1", 0), dashboard.DashboardHandler
        )
        self.http_thread = threading.Thread(target=self.http_server.serve_forever)
        self.http_thread.start()

    def tearDown(self):
        self.http_server.shutdown()
        self.http_server.server_close()
        self.http_thread.join(timeout=2)
        self.store_patch.stop()
        self.settings_patch.stop()
        self.temp_dir.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.http_server.server_port)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        result = response.status, response.read()
        connection.close()
        return result

    def test_authenticated_metric_push_and_target_view(self):
        payload = json.dumps({
            "schema_version": 1,
            "target": "llm-windows-01",
            "instances": [{"model": "demo-model", "state": "busy"}],
        })
        status, _ = self.request(
            "POST", "/api/v1/metrics", payload,
            {"Authorization": "Bearer wrong", "Content-Type": "application/json"},
        )
        self.assertEqual(status, 401)
        status, _ = self.request(
            "POST", "/api/v1/metrics", payload,
            {"Authorization": "Bearer test-token", "Content-Type": "application/json"},
        )
        self.assertEqual(status, 202)
        status, body = self.request("GET", "/api/v1/targets")
        self.assertEqual(status, 200)
        self.assertIn(b"demo-model", body)

    def test_authenticated_log_batch_ingest(self):
        payload = json.dumps({
            "schema_version": 1,
            "target": "llm-windows-01",
            "events": [{
                "app_name": "llama-server-demo-model",
                "severity": 6,
                "message": "slot print_timing: prompt processing, n_tokens = 512, progress = 0.06",
                "event_time": "2026-12-29T12:26:58Z",
            }],
        })
        status, _ = self.request(
            "POST", "/api/v1/logs", payload,
            {"Authorization": "Bearer wrong", "Content-Type": "application/json"},
        )
        self.assertEqual(status, 401)
        status, body = self.request(
            "POST", "/api/v1/logs", payload,
            {"Authorization": "Bearer test-token", "Content-Type": "application/json"},
        )
        self.assertEqual(status, 202)
        self.assertIn(b'"count":1', body)
        logs = self.store.recent_logs(limit=1)
        self.assertEqual(logs[0]["hostname"], "llm-windows-01.example.invalid")
        self.assertEqual(logs[0]["app_name"], "llama-server-demo-model")
        self.assertIn("progress = 0.06", logs[0]["message"])

    def test_log_batch_rejects_unknown_target(self):
        payload = json.dumps({
            "schema_version": 1,
            "target": "unknown",
            "events": [{"app_name": "llama-server", "message": "test"}],
        })
        status, _ = self.request(
            "POST", "/api/v1/logs", payload,
            {"Authorization": "Bearer test-token", "Content-Type": "application/json"},
        )
        self.assertEqual(status, 403)

    def test_https_listener_requires_certificate_and_key_together(self):
        configured = replace(self.settings, https_cert=Path("certificate.pem"))
        with patch.object(dashboard, "settings", configured):
            with self.assertRaisesRegex(RuntimeError, "gemeinsam gesetzt"):
                dashboard.make_https_server()

    def test_unknown_syslog_host_is_not_accepted(self):
        syslog_server = dashboard.SyslogServer(
            ("127.0.0.1", 0), dashboard.SyslogHandler
        )
        thread = threading.Thread(target=syslog_server.serve_forever)
        thread.start()
        try:
            message = b"<134>1 2026-12-29T09:00:00Z unknown-host llama-server 42 - - secret"
            with socket.create_connection(syslog_server.server_address, timeout=2) as client:
                client.sendall(str(len(message)).encode() + b" " + message)
            time.sleep(0.05)
            self.assertEqual(self.store.recent_logs(), [])
        finally:
            syslog_server.shutdown()
            syslog_server.server_close()
            thread.join(timeout=2)

    def test_log_api_filters_by_model_and_maximum_severity(self):
        self.store.add_log("llm-windows-01.example.invalid", "llama-server-demo-a",
                           4, "warning", "raw warning")
        self.store.add_log("llm-windows-01.example.invalid", "llama-server-demo-b",
                           6, "info", "raw info")
        status, body = self.request(
            "GET", "/api/v1/logs?app_name=llama-server-demo-a&severity_max=4"
        )
        self.assertEqual(status, 200)
        logs = json.loads(body)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["message"], "warning")

    def test_log_api_rejects_invalid_severity(self):
        status, _ = self.request("GET", "/api/v1/logs?severity_max=8")
        self.assertEqual(status, 400)

    def test_dev_mode_proxies_only_supported_live_get_endpoints(self):
        live_settings = replace(
            self.settings,
            dev_mode=True,
            dev_live_url="http://live-dashboard.example.invalid",
        )
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'[{"id":"live-target","metrics":null}]'
        with patch.object(dashboard, "settings", live_settings), patch(
            "dashboard.app.urlopen", return_value=response
        ) as open_url:
            status, body = self.request("GET", "/api/v1/targets?source=live")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)[0]["id"], "live-target")
        request = open_url.call_args.args[0]
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.full_url, "http://live-dashboard.example.invalid/api/v1/targets")

    def test_dev_mode_live_proxy_forwards_only_log_filters(self):
        live_settings = replace(
            self.settings,
            dev_mode=True,
            dev_live_url="http://live-dashboard.example.invalid",
        )
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b"[]"
        with patch.object(dashboard, "settings", live_settings), patch(
            "dashboard.app.urlopen", return_value=response
        ) as open_url:
            status, _ = self.request(
                "GET",
                "/api/v1/logs?source=live&limit=20&app_name=llama-server-demo&ignored=bad",
            )
        self.assertEqual(status, 200)
        request = open_url.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "http://live-dashboard.example.invalid/api/v1/logs?limit=20&app_name=llama-server-demo",
        )

    def test_dev_mode_proxies_only_lpcache_stats_get_endpoint(self):
        live_settings = replace(
            self.settings,
            dev_mode=True,
            dev_lpcache_url="http://live-lpcache.example.invalid:9931",
        )
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'{"recent":[],"kv_cache":[]}'
        with patch.object(dashboard, "settings", live_settings), patch(
            "dashboard.app.urlopen", return_value=response
        ) as open_url:
            status, body = self.request("GET", "/api/v1/lpcache/stats?source=live")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"recent": [], "kv_cache": []})
        request = open_url.call_args.args[0]
        self.assertEqual(request.method, "GET")
        self.assertEqual(
            request.full_url,
            "http://live-lpcache.example.invalid:9931/dashboard/api/stats",
        )

    def test_lpcache_stats_are_unavailable_without_configuration_or_in_static_dev_mode(
        self,
    ):
        for live_settings, path in (
            (replace(self.settings, dev_mode=False), "/api/v1/lpcache/stats"),
            (replace(self.settings, dev_mode=True), "/api/v1/lpcache/stats?source=static"),
        ):
            with patch.object(dashboard, "settings", live_settings), patch(
                "dashboard.app.urlopen"
            ) as open_url:
                status, _ = self.request("GET", path)
            self.assertEqual(status, 503 if not live_settings.dev_mode else 404)
            open_url.assert_not_called()

    def test_production_lpcache_stats_uses_configured_live_url(self):
        live_settings = replace(
            self.settings,
            lpcache_url="http://lpcache.example.invalid:9931",
        )
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'{"recent":[],"kv_cache":[]}'
        with patch.object(dashboard, "settings", live_settings), patch(
            "dashboard.app.urlopen", return_value=response
        ) as open_url:
            status, body = self.request("GET", "/api/v1/lpcache/stats")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"recent": [], "kv_cache": []})
        request = open_url.call_args.args[0]
        self.assertEqual(request.method, "GET")
        self.assertEqual(
            request.full_url,
            "http://lpcache.example.invalid:9931/dashboard/api/stats",
        )

    def test_lpcache_stats_rejects_urls_with_credentials(self):
        live_settings = replace(
            self.settings,
            dev_mode=True,
            dev_lpcache_url="http://user:secret@live-lpcache.example.invalid:9931",
        )
        with patch.object(dashboard, "settings", live_settings), patch(
            "dashboard.app.urlopen"
        ) as open_url:
            status, body = self.request("GET", "/api/v1/lpcache/stats?source=live")
        self.assertEqual(status, 503)
        self.assertIn("ungueltig", json.loads(body)["detail"])
        open_url.assert_not_called()

    def test_dev_mode_exposes_configured_lpcache_dashboard_link(self):
        live_settings = replace(
            self.settings,
            dev_mode=True,
            dev_lpcache_url="http://live-lpcache.example.invalid:9931",
        )
        with patch.object(dashboard, "settings", live_settings):
            status, body = self.request(
                "GET", "/api/v1/lpcache/dashboard-link?source=live"
            )
        self.assertEqual(status, 200)
        self.assertEqual(
            json.loads(body)["url"],
            "http://live-lpcache.example.invalid:9931/dashboard",
        )

    def test_production_exposes_configured_lpcache_dashboard_link(self):
        live_settings = replace(
            self.settings,
            lpcache_url="http://lpcache.example.invalid:9931",
        )
        with patch.object(dashboard, "settings", live_settings):
            status, body = self.request("GET", "/api/v1/lpcache/dashboard-link")
        self.assertEqual(status, 200)
        self.assertEqual(
            json.loads(body)["url"],
            "http://lpcache.example.invalid:9931/dashboard",
        )

    def test_content_security_policy_allows_configured_lpcache_frame(self):
        live_settings = replace(
            self.settings,
            lpcache_url="http://lpcache.example.invalid:9931",
        )
        with patch.object(dashboard, "settings", live_settings):
            connection = http.client.HTTPConnection(
                "127.0.0.1", self.http_server.server_port
            )
            connection.request("GET", "/")
            response = connection.getresponse()
            response.read()
            csp = response.getheader("Content-Security-Policy")
            connection.close()
        self.assertIn(
            "frame-src 'self' http://lpcache.example.invalid:9931", csp
        )

    def test_dev_mode_without_live_url_returns_service_unavailable(self):
        live_settings = replace(self.settings, dev_mode=True, dev_live_url=None)
        with patch.object(dashboard, "settings", live_settings):
            status, body = self.request("GET", "/api/v1/targets?source=live")
        self.assertEqual(status, 503)
        self.assertIn("nicht konfiguriert", json.loads(body)["detail"])

    def test_production_mode_ignores_live_source_parameter(self):
        self.store.add_metrics("llm-windows-01", {"target": "llm-windows-01", "instances": []})
        with patch.object(dashboard, "settings", self.settings), patch(
            "dashboard.app.urlopen"
        ) as open_url:
            status, body = self.request("GET", "/api/v1/targets?source=live")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)[0]["metrics"]["target"], "llm-windows-01")
        open_url.assert_not_called()

    def test_disallowed_ipv4_source_is_rejected(self):
        restricted = replace(
            self.settings,
            allowed_ipv4_cidrs=(ipaddress.ip_network("192.0.2.0/24"),),
        )
        with patch.object(dashboard, "settings", restricted):
            status, body = self.request("GET", "/")
        self.assertEqual(status, 403)
        self.assertIn("Quell-IP", body.decode())

    def test_local_metrics_push_bypasses_cidr_but_requires_token(self):
        restricted = replace(
            self.settings,
            allowed_ipv4_cidrs=(ipaddress.ip_network("192.0.2.0/24"),),
        )
        with patch.object(dashboard, "settings", restricted):
            status, _ = self.request(
                "POST",
                "/api/v1/metrics",
                json.dumps({"schema_version": 1, "target": "llm-windows-01", "instances": []}),
                {"Authorization": "Bearer wrong", "Content-Type": "application/json"},
            )
        self.assertEqual(status, 401)

    def test_ipv4_cidr_parser_rejects_ipv6_and_host_bits(self):
        with self.assertRaises(ValueError):
            parse_ipv4_networks("::/0")
        with self.assertRaises(ValueError):
            parse_ipv4_networks("192.0.2.1/24")
        self.assertEqual(
            parse_ipv4_networks("192.0.2.0/24, 0.0.0.0/0"),
            (
                ipaddress.ip_network("192.0.2.0/24"),
                ipaddress.ip_network("0.0.0.0/0"),
            ),
        )


if __name__ == "__main__":
    unittest.main()
