from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import logging
import mimetypes
import os
from pathlib import Path
import socketserver
import ssl
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

from dashboard.config import settings
from dashboard.puller import (
    OFFLINE_FAILURE_THRESHOLD,
    MetricsScheduler,
    load_target_config,
    parse_pull_target,
)
from dashboard.storage import Store
from dashboard.syslog import decode_octet_counted, parse_syslog

logger = logging.getLogger("lokal-llm-dashboard")
store = Store(settings.database)
MAX_SYSLOG_FRAME = 1_048_576
MAX_LIVE_API_RESPONSE = 2 * 1024 * 1024
LIVE_API_PATHS = {"/api/v1/targets", "/api/v1/logs"}
LPCACHE_STATS_PATH = "/dashboard/api/stats"
WEB_DIR = Path(__file__).parent / "web"


def configured_targets() -> list[dict]:
    return [item for item in load_target_config(settings.targets) if item.get("enabled", True)]


def configured_syslog_hosts() -> set[str]:
    hosts: set[str] = set()
    for target in configured_targets():
        hosts.add(str(target.get("hostname", "")).casefold())
        hosts.add(str(target.get("id", "")).casefold())
        hosts.update(str(alias).casefold() for alias in target.get("aliases", []))
    return hosts - {""}


class SyslogHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        buffer = bytearray()
        while True:
            try:
                chunk = self.request.recv(16_384)
                if not chunk:
                    return
                buffer.extend(chunk)
                if len(buffer) > MAX_SYSLOG_FRAME * 2:
                    logger.warning("Syslog-Pufferlimit ueberschritten; Verbindung beendet")
                    return
                for raw in decode_octet_counted(buffer):
                    message = parse_syslog(raw)
                    if message.hostname.casefold() not in configured_syslog_hosts():
                        logger.warning("Syslog von nicht konfiguriertem Host verworfen: %s",
                                       message.hostname)
                        continue
                    store.add_log(message.hostname, message.app_name, message.severity,
                                  message.message, message.raw, message.event_time)
            except (ConnectionError, OSError):
                return
            except Exception:
                logger.exception("Syslog-Meldung konnte nicht gespeichert werden")


class SyslogServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, address, handler):
        super().__init__(address, handler)
        cert = os.getenv("LLD_SYSLOG_TLS_CERT")
        key = os.getenv("LLD_SYSLOG_TLS_KEY")
        if bool(cert) != bool(key):
            raise RuntimeError("LLD_SYSLOG_TLS_CERT und LLD_SYSLOG_TLS_KEY muessen gemeinsam gesetzt sein")
        client_ca = os.getenv("LLD_SYSLOG_CLIENT_CA")
        if client_ca and not (cert and key):
            raise RuntimeError("Client-CA setzt TLS-Zertifikat und Schluessel voraus")
        self.tls_context = None
        if cert and key:
            context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            context.load_cert_chain(certfile=cert, keyfile=key)
            if client_ca:
                context.load_verify_locations(cafile=client_ca)
                context.verify_mode = ssl.CERT_REQUIRED
            self.tls_context = context

    def get_request(self):
        request, client_address = super().get_request()
        if self.tls_context:
            request.settimeout(10)
            request = self.tls_context.wrap_socket(request, server_side=True)
            request.settimeout(60)
        return request, client_address


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "lokal-llm-dashboard"
    sys_version = ""

    def log_message(self, fmt: str, *args) -> None:
        logger.info("%s - %s", self.client_address[0], fmt % args)

    def send_json(self, status: int, value) -> None:
        body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def proxy_live_api(self, path: str, query: dict[str, list[str]]) -> None:
        if path not in LIVE_API_PATHS:
            self.send_json(404, {"detail": "Nicht gefunden"})
            return
        if not settings.dev_live_url:
            self.send_json(503, {"detail": "Live-Quelle ist lokal nicht konfiguriert"})
            return
        base = urlparse(settings.dev_live_url)
        if (
            base.scheme not in {"http", "https"}
            or not base.hostname
            or base.username
            or base.password
            or base.path not in {"", "/"}
            or base.query
            or base.fragment
        ):
            self.send_json(503, {"detail": "Live-Quellen-URL ist ungueltig"})
            return
        forwarded_query = {
            key: values for key, values in query.items()
            if key in {"limit", "hostname", "app_name", "severity_max"}
        }
        url = f"{settings.dev_live_url.rstrip('/')}{path}"
        if forwarded_query:
            url += f"?{urlencode(forwarded_query, doseq=True)}"
        try:
            request = Request(url, headers={"Accept": "application/json"}, method="GET")
            with urlopen(request, timeout=5) as response:
                body = response.read(MAX_LIVE_API_RESPONSE + 1)
                status = response.status
        except HTTPError as error:
            self.send_json(error.code, {"detail": "Live-Quelle hat die Anfrage abgelehnt"})
            return
        except (OSError, URLError, TimeoutError, ValueError) as error:
            logger.warning("Live-Dashboard nicht erreichbar: %s", error)
            self.send_json(502, {"detail": "Live-Quelle ist nicht erreichbar"})
            return
        if len(body) > MAX_LIVE_API_RESPONSE:
            self.send_json(502, {"detail": "Antwort der Live-Quelle ist zu gross"})
            return
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(502, {"detail": "Live-Quelle lieferte keine gueltige JSON-Antwort"})
            return
        self.send_json(status, payload)

    def proxy_lpcache_stats(self) -> None:
        base_url = settings.lpcache_url or (
            settings.dev_lpcache_url if settings.dev_mode else None
        )
        if not base_url:
            self.send_json(503, {"detail": "LPCache-Quelle ist nicht konfiguriert"})
            return
        base = urlparse(base_url)
        if (
            base.scheme not in {"http", "https"}
            or not base.hostname
            or base.username
            or base.password
            or base.path not in {"", "/"}
            or base.query
            or base.fragment
        ):
            self.send_json(503, {"detail": "LPCache-Live-URL ist ungueltig"})
            return
        url = f"{base_url.rstrip('/')}{LPCACHE_STATS_PATH}"
        try:
            request = Request(url, headers={"Accept": "application/json"}, method="GET")
            with urlopen(request, timeout=5) as response:
                body = response.read(MAX_LIVE_API_RESPONSE + 1)
                status = response.status
        except HTTPError as error:
            self.send_json(error.code, {"detail": "LPCache hat die Anfrage abgelehnt"})
            return
        except (OSError, URLError, TimeoutError, ValueError) as error:
            logger.warning("LPCache-Statistik nicht erreichbar: %s", error)
            self.send_json(502, {"detail": "LPCache-Live-Quelle ist nicht erreichbar"})
            return
        if len(body) > MAX_LIVE_API_RESPONSE:
            self.send_json(502, {"detail": "LPCache-Antwort ist zu gross"})
            return
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(502, {"detail": "LPCache lieferte keine gueltige JSON-Antwort"})
            return
        self.send_json(status, payload)

    def client_is_allowed(self) -> bool:
        try:
            address = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return False
        if address.version != 4:
            return False
        return any(address in network for network in settings.allowed_ipv4_cidrs)

    def client_is_loopback(self) -> bool:
        try:
            return ipaddress.ip_address(self.client_address[0]).is_loopback
        except ValueError:
            return False

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/healthz":
            if not self.client_is_loopback():
                self.send_json(403, {"detail": "Healthcheck ist nur lokal verfuegbar"})
                return
            self.send_json(200, {"status": "ok"})
            return
        if not self.client_is_allowed():
            self.send_json(403, {"detail": "Quell-IP ist nicht zugelassen"})
            return
        if parsed.path == "/api/v1/dev-mode":
            self.send_json(200, {"enabled": settings.dev_mode})
        elif parsed.path == "/api/v1/config":
            self.send_json(200, {
                "pull_interval": settings.pull_interval,
                "ui_refresh_interval": settings.ui_refresh_interval,
            })
        elif parsed.path == "/api/v1/lpcache/stats":
            query = parse_qs(parsed.query)
            if settings.dev_mode and query.get("source") != ["live"]:
                self.send_json(404, {"detail": "Nicht gefunden"})
            elif settings.dev_mode and not ipaddress.ip_address(
                self.client_address[0]
            ).is_loopback:
                self.send_json(403, {"detail": "LPCache-Live-Proxy ist nur lokal verfuegbar"})
            else:
                self.proxy_lpcache_stats()
        elif parsed.path == "/api/v1/lpcache/dashboard-link":
            query = parse_qs(parsed.query)
            if settings.dev_mode and query.get("source") != ["live"]:
                self.send_json(404, {"detail": "Nicht gefunden"})
            elif settings.dev_mode and not ipaddress.ip_address(
                self.client_address[0]
            ).is_loopback:
                self.send_json(403, {"detail": "LPCache-Live-Proxy ist nur lokal verfuegbar"})
            else:
                base_url = settings.lpcache_url or (
                    settings.dev_lpcache_url if settings.dev_mode else None
                )
                if not base_url:
                    self.send_json(503, {"detail": "LPCache-Quelle ist nicht konfiguriert"})
                    return
                base = urlparse(base_url)
                if (
                    base.scheme not in {"http", "https"}
                    or not base.hostname
                    or base.username
                    or base.password
                    or base.path not in {"", "/"}
                    or base.query
                    or base.fragment
                ):
                    self.send_json(503, {"detail": "LPCache-Live-URL ist ungueltig"})
                else:
                    self.send_json(
                        200,
                        {"url": f"{base_url.rstrip('/')}/dashboard"},
                    )
        elif parsed.path == "/api/v1/targets":
            query = parse_qs(parsed.query)
            if settings.dev_mode and query.get("source") == ["live"]:
                if not ipaddress.ip_address(self.client_address[0]).is_loopback:
                    self.send_json(403, {"detail": "Live-Proxy ist nur lokal verfuegbar"})
                    return
                self.proxy_live_api(parsed.path, query)
                return
            latest = {item["target"]: item for item in store.latest_metrics()}
            states = store.target_states()
            source_states = store.source_states()
            host_metrics = store.host_metrics()
            targets = []
            for target in configured_targets():
                pull_target = parse_pull_target(target)
                entry = {
                    key: target[key]
                    for key in ("id", "name", "hostname", "aliases", "enabled", "os")
                    if key in target
                }
                entry["models"] = []
                entry["host_metrics"] = host_metrics.get(target["id"])
                state = states.get(target["id"])
                failures = state["consecutive_failures"] if state else 0
                entry["status"] = {
                    "configured": pull_target is not None,
                    "configuration_error": bool(target.get("url"))
                    and pull_target is None,
                    "offline": pull_target is not None
                    and failures >= OFFLINE_FAILURE_THRESHOLD,
                    "consecutive_failures": failures,
                    "last_contact": state["last_contact"] if state else None,
                    "last_error": state["last_error"] if state else None,
                }
                if pull_target is not None:
                    for model in pull_target.models:
                        snapshot_id = f"{target['id']}/{model.id}"
                        source_state = source_states.get(snapshot_id, {})
                        entry["models"].append({
                            "id": model.id,
                            "name": model.name,
                            "route_model": model.route_model,
                            "snapshot": latest.get(snapshot_id),
                            "sources": source_state,
                        })
                targets.append(entry)
            self.send_json(200, targets)
        elif parsed.path == "/api/v1/logs":
            query = parse_qs(parsed.query)
            if settings.dev_mode and query.get("source") == ["live"]:
                if not ipaddress.ip_address(self.client_address[0]).is_loopback:
                    self.send_json(403, {"detail": "Live-Proxy ist nur lokal verfuegbar"})
                    return
                self.proxy_live_api(parsed.path, query)
                return
            try:
                limit = max(1, min(int(query.get("limit", ["100"])[0]), 500))
            except ValueError:
                self.send_json(400, {"detail": "Ungueltiger limit-Wert"})
                return
            hostname = query.get("hostname", [None])[0]
            app_name = query.get("app_name", [None])[0]
            try:
                severity_max = (
                    int(query["severity_max"][0]) if "severity_max" in query else None
                )
            except ValueError:
                self.send_json(400, {"detail": "Ungueltiger severity_max-Wert"})
                return
            if severity_max is not None and not 0 <= severity_max <= 7:
                self.send_json(400, {"detail": "severity_max muss zwischen 0 und 7 liegen"})
                return
            self.send_json(
                200,
                store.recent_logs(limit, hostname, app_name, severity_max),
            )
        elif parsed.path == "/":
            self.send_file(WEB_DIR / "index.html")
        elif parsed.path.startswith("/static/"):
            relative = parsed.path.removeprefix("/static/")
            requested = (WEB_DIR / relative).resolve()
            if WEB_DIR.resolve() not in requested.parents:
                self.send_json(404, {"detail": "Nicht gefunden"})
                return
            self.send_file(requested)
        else:
            self.send_json(404, {"detail": "Nicht gefunden"})

    def send_file(self, path: Path) -> None:
        try:
            body = path.read_bytes()
        except (OSError, IsADirectoryError):
            self.send_json(404, {"detail": "Nicht gefunden"})
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        csp = "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        lpcache_url = settings.lpcache_url or (
            settings.dev_lpcache_url if settings.dev_mode else None
        )
        if lpcache_url:
            base = urlparse(lpcache_url)
            if (
                base.scheme in {"http", "https"}
                and base.hostname
                and not base.username
                and not base.password
                and base.path in {"", "/"}
                and not base.query
                and not base.fragment
            ):
                csp += f"; frame-src 'self' {base.scheme}://{base.netloc}"
        self.send_header("Content-Security-Policy", csp)
        self.end_headers()
        self.wfile.write(body)

def make_https_server():
    if bool(settings.https_cert) != bool(settings.https_key):
        raise RuntimeError("LLD_HTTPS_CERT und LLD_HTTPS_KEY muessen gemeinsam gesetzt sein")
    if not settings.https_cert:
        return None
    host = settings.https_host or "0.0.0.0"
    server = ThreadingHTTPServer((host, settings.https_port), DashboardHandler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(settings.https_cert), str(settings.https_key))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    return server


def run() -> None:
    logging.basicConfig(level=os.getenv("LLD_LOG_LEVEL", "INFO"))
    store.initialize()
    scheduler = MetricsScheduler(store)
    scheduler.start()
    logger.info(
        "Pull-Metriker gestartet (Intervall %s s, Timeout %s s)",
        scheduler.interval, scheduler.timeout,
    )
    syslog_server = SyslogServer((settings.syslog_host, settings.syslog_port), SyslogHandler)
    syslog_thread = threading.Thread(target=syslog_server.serve_forever, daemon=True)
    syslog_thread.start()
    http_server = ThreadingHTTPServer((settings.host, settings.port), DashboardHandler)
    http_server.daemon_threads = True
    https_server = make_https_server()
    https_thread = None
    if https_server:
        https_server.daemon_threads = True
        https_thread = threading.Thread(target=https_server.serve_forever, daemon=True)
        https_thread.start()
        logger.info("Dashboard HTTPS lauscht auf https://%s:%s",
                    settings.https_host or "0.0.0.0", settings.https_port)
    logger.info("Dashboard lauscht auf http://%s:%s", settings.host, settings.port)
    transport = "Syslog/TLS" if syslog_server.tls_context else "Syslog/TCP"
    logger.info("%s lauscht auf %s:%s", transport, settings.syslog_host, settings.syslog_port)
    try:
        http_server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Beende Dashboard")
    finally:
        scheduler.stop()
        http_server.server_close()
        if https_server:
            https_server.shutdown()
            https_server.server_close()
        if https_thread:
            https_thread.join(timeout=2)
        syslog_server.shutdown()
        syslog_server.server_close()
        syslog_thread.join(timeout=2)


if __name__ == "__main__":
    run()
