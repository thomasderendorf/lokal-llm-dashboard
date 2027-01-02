"""Docker update/rollback smoke test using two distinct builds of this revision."""

import json
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen
import uuid


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/slots?"):
            content_type, body = "application/json", b"[]"
        elif self.path.startswith("/metrics?"):
            content_type = "text/plain"
            body = (
                b"# TYPE llamacpp:prompt_cache_disk_bytes gauge\n"
                b"llamacpp:prompt_cache_disk_bytes 2048\n"
            )
        elif self.path == "/dashboard/api/stats":
            content_type, body = "application/json", b'{"fixture":"lpcache"}'
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def docker(*args):
    result = subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def http_json(url, context=None):
    with urlopen(url, timeout=5, context=context) as response:
        return response.status, json.load(response)


def wait_for(check, description, timeout=35):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                return result
        except Exception as error:
            last_error = error
        time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for {description}: {last_error}")


def mapped_port(name, port):
    mapping = docker("port", name, f"{port}/tcp")
    return int(mapping.rsplit(":", 1)[1])


def start_container(
    name, image, volume, targets, gateway, cert_dir,
    cache_url=None, https=False,
):
    command = [
        "run", "-d", "--name", name,
        "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
        "--read-only", "--tmpfs", "/tmp",
        "--add-host=host.docker.internal:host-gateway",
        "-p", "127.0.0.1::8000",
        "-p", "127.0.0.1::5514",
        "--mount", f"type=volume,source={volume},target=/data",
        "--mount", f"type=bind,source={targets},target=/app/config/targets.toml,readonly",
        "-e", f"LLD_ALLOWED_IPV4_CIDRS=127.0.0.1/32,{gateway}/32",
        "-e", "LLD_HOST=0.0.0.0",
        "-e", "LLD_SYSLOG_HOST=0.0.0.0",
        "-e", "LLD_PULL_INTERVAL=1",
        "-e", "LLD_TARGETS=/app/config/targets.toml",
        "-e", "LLD_DATABASE=/data/dashboard.sqlite3",
    ]
    if https:
        command.extend([
            "-p", "127.0.0.1::8443",
            "--mount", f"type=bind,source={cert_dir},target=/run/certs,readonly",
            "-e", "LLD_HTTPS_HOST=0.0.0.0",
            "-e", "LLD_HTTPS_CERT=/run/certs/cert.pem",
            "-e", "LLD_HTTPS_KEY=/run/certs/key.pem",
        ])
    if cache_url:
        command.extend(["-e", f"LLD_LPCACHE_URL={cache_url}"])
    command.append(image)
    docker(*command)


def wait_healthy(name):
    def healthy():
        status = docker(
            "inspect", name,
            "--format", "{{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}",
        )
        if status == "healthy":
            return True
        if status == "unhealthy":
            raise RuntimeError(docker("logs", name))
        return False
    wait_for(healthy, f"{name} healthcheck")


def assert_old_database_migration(image, volume, root):
    legacy = root / "legacy.sqlite3"
    import sqlite3
    from datetime import datetime, timezone

    with sqlite3.connect(legacy) as db:
        db.execute(
            """CREATE TABLE logs (
               id INTEGER PRIMARY KEY, received_at TEXT NOT NULL,
               hostname TEXT NOT NULL, app_name TEXT, severity INTEGER,
               message TEXT NOT NULL, raw TEXT NOT NULL)"""
        )
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        db.execute(
            """INSERT INTO logs(received_at, hostname, app_name, severity, message, raw)
               VALUES (?, 'ci-node', 'legacy', 6, 'legacy record', 'legacy raw')""",
            (now,),
        )
    seed = docker(
        "run", "--rm", "--user", "0:0",
        "--mount", f"type=volume,source={volume},target=/data",
        "--mount", f"type=bind,source={legacy},target=/tmp/legacy.sqlite3,readonly",
        image,
        "python", "-c",
        "import os,shutil; shutil.copyfile('/tmp/legacy.sqlite3','/data/dashboard.sqlite3'); "
        "os.chown('/data/dashboard.sqlite3',10001,10001)",
    )
    del seed


def backup_volume(image, source_volume, destination_volume):
    docker(
        "run", "--rm", "--user", "0:0",
        "--mount", f"type=volume,source={source_volume},target=/source,readonly",
        "--mount", f"type=volume,source={destination_volume},target=/backup",
        image,
        "python", "-c",
        "import os,shutil; "
        "os.chown('/backup',10001,10001); "
        "[(shutil.copy2('/source/'+name,'/backup/'+name), "
        "os.chown('/backup/'+name,10001,10001)) "
        "for name in os.listdir('/source') "
        "if os.path.isfile('/source/'+name)]",
    )


def image_id(image):
    return docker("image", "inspect", "--format", "{{.Id}}", image)


def image_version(image):
    return docker(
        "image", "inspect", "--format",
        '{{index .Config.Labels "org.opencontainers.image.version"}}',
        image,
    )


def assert_container_image(name, expected_image):
    configured = docker("inspect", name, "--format", "{{.Config.Image}}")
    running_id = docker("inspect", name, "--format", "{{.Image}}")
    if configured != expected_image or running_id != image_id(expected_image):
        raise AssertionError("Container is not running the expected image reference")


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: container_smoke.py BEFORE_IMAGE AFTER_IMAGE")
    before_image, after_image = sys.argv[1:]
    if image_id(before_image) == image_id(after_image):
        raise AssertionError("Update test images must be distinct builds")
    if image_version(before_image) != "ci-before" or image_version(after_image) != "ci-after":
        raise AssertionError("Update test image labels do not identify both builds")
    network = json.loads(docker("network", "inspect", "bridge"))[0]
    gateway = network["IPAM"]["Config"][0]["Gateway"]
    volume = docker("volume", "create", f"lld-ci-{uuid.uuid4().hex}")
    backup = docker("volume", "create", f"lld-ci-backup-{uuid.uuid4().hex}")
    name = f"lld-ci-{uuid.uuid4().hex[:12]}"
    second_name = f"{name}-update"
    rollback_name = f"{name}-rollback"
    server = ThreadingHTTPServer(("0.0.0.0", 0), FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            targets = root / "targets.toml"
            targets.write_text(
                f'''[[targets]]
id = "ci-node"
name = "Container test"
hostname = "ci-node"
aliases = ["ci-node"]
enabled = true
url = "http://host.docker.internal:{server.server_port}"

[[targets.models]]
id = "fixture"
name = "Fixture model"
route_model = "fixture"
''',
                encoding="utf-8",
            )
            cert_dir = root / "certs"
            cert_dir.mkdir()
            subprocess.run(
                [
                    "openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048",
                    "-keyout", str(cert_dir / "key.pem"),
                    "-out", str(cert_dir / "cert.pem"),
                    "-days", "1", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
                ],
                check=True,
                capture_output=True,
            )
            # openssl creates key.pem with mode 0600; the unprivileged
            # container user (UID 10001) must read both files to start TLS.
            (cert_dir / "cert.pem").chmod(0o644)
            (cert_dir / "key.pem").chmod(0o644)
            assert_old_database_migration(before_image, volume, root)

            start_container(name, before_image, volume, targets, gateway, cert_dir)
            wait_healthy(name)
            assert_container_image(name, before_image)
            http_port = mapped_port(name, 8000)
            syslog_port = mapped_port(name, 5514)
            base = f"http://127.0.0.1:{http_port}"

            def pulled_snapshot():
                targets_response = http_json(f"{base}/api/v1/targets")[1]
                return any(
                    model.get("snapshot")
                    for target in targets_response
                    for model in target.get("models", [])
                )

            wait_for(
                pulled_snapshot,
                "puller metrics from fixture endpoint",
            )
            try:
                http_json(f"{base}/api/v1/lpcache/stats")
            except HTTPError as error:
                assert error.code == 503
            else:
                raise AssertionError("LPCache must be optional when not configured")
            with socket.create_connection(("127.0.0.1", syslog_port), timeout=5) as client:
                client.sendall(
                    b"<134>1 2027-01-02T00:00:00Z ci-node test-app 1 - - "
                    b"container smoke log\n"
                )
            wait_for(
                lambda: "container smoke log" in json.dumps(
                    http_json(f"{base}/api/v1/logs?limit=10")[1]
                ),
                "TCP Syslog persistence",
            )
            logs = http_json(f"{base}/api/v1/logs?limit=10")[1]
            legacy = next(item for item in logs if item["message"] == "legacy record")
            assert "event_time" in legacy
            assert any(item["message"] == "container smoke log" for item in logs)

            docker("stop", "--time", "15", name)
            docker("rm", name)
            backup_volume(before_image, volume, backup)
            cache_url = f"http://host.docker.internal:{server.server_port}"
            start_container(
                second_name, after_image, volume, targets, gateway, cert_dir,
                cache_url, https=True,
            )
            wait_healthy(second_name)
            assert_container_image(second_name, after_image)
            https_port = mapped_port(second_name, 8443)
            tls = ssl.create_default_context(cafile=str(cert_dir / "cert.pem"))
            status, config = http_json(
                f"https://127.0.0.1:{https_port}/api/v1/config",
                context=tls,
            )
            assert status == 200
            assert config == {"pull_interval": 1, "ui_refresh_interval": 2}
            status, cache = http_json(
                f"http://127.0.0.1:{mapped_port(second_name, 8000)}"
                "/api/v1/lpcache/stats"
            )
            assert status == 200 and cache == {"fixture": "lpcache"}
            persisted = http_json(
                f"http://127.0.0.1:{mapped_port(second_name, 8000)}"
                "/api/v1/logs?limit=10"
            )[1]
            legacy = next(item for item in persisted if item["message"] == "legacy record")
            assert "event_time" in legacy
            assert any(item["message"] == "container smoke log" for item in persisted)

            docker("stop", "--time", "15", second_name)
            docker("rm", second_name)
            start_container(
                rollback_name, before_image, backup, targets, gateway, cert_dir
            )
            wait_healthy(rollback_name)
            assert_container_image(rollback_name, before_image)
            rollback_logs = http_json(
                f"http://127.0.0.1:{mapped_port(rollback_name, 8000)}"
                "/api/v1/logs?limit=10"
            )[1]
            legacy = next(item for item in rollback_logs if item["message"] == "legacy record")
            assert "event_time" in legacy
            assert any(item["message"] == "container smoke log" for item in rollback_logs)
            print(
                "Container update/rollback passed across distinct CI builds; "
                "no historical release-to-release compatibility is asserted."
            )
    finally:
        for container in (name, second_name, rollback_name):
            subprocess.run(
                ["docker", "rm", "-f", container],
                check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        for current_volume in (volume, backup):
            subprocess.run(
                ["docker", "volume", "rm", current_volume],
                check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


if __name__ == "__main__":
    main()
