"""Start a child process, persist its output briefly, and forward it via TLS syslog."""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading


MAX_LINE_BYTES = 256 * 1024
APP_RE = re.compile(r"^[A-Za-z0-9_.-]{1,48}$")


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def encode_syslog(hostname: str, app_name: str, message: str, event_time: str) -> bytes:
    safe_host = re.sub(r"[^A-Za-z0-9_.-]", "-", hostname)[:255] or "unknown"
    safe_app = app_name if APP_RE.fullmatch(app_name) else "llama-server"
    raw = f"<134>1 {event_time} {safe_host} {safe_app} - - - {message}".encode(
        "utf-8", errors="replace"
    )
    return str(len(raw)).encode("ascii") + b" " + raw


class DiskSpool:
    def __init__(self, path: Path, max_bytes: int):
        self.path = path
        self.max_bytes = max_bytes
        self.lock = threading.Lock()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(path.parent, 0o700)
        with closing(self._connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS pending (
                    id INTEGER PRIMARY KEY,
                    event_time TEXT NOT NULL,
                    message TEXT NOT NULL,
                    byte_count INTEGER NOT NULL
                )"""
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        if os.name != "nt":
            os.chmod(self.path, 0o600)
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def append(self, message: str) -> int:
        size = len(message.encode("utf-8", errors="replace"))
        if size > min(MAX_LINE_BYTES, self.max_bytes):
            return 1
        dropped = 0
        with self.lock, closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO pending(event_time, message, byte_count) VALUES (?, ?, ?)",
                (timestamp(), message, size),
            )
            total = db.execute("SELECT COALESCE(SUM(byte_count), 0) FROM pending").fetchone()[0]
            while total > self.max_bytes:
                row = db.execute(
                    "SELECT id, byte_count FROM pending ORDER BY id LIMIT 1"
                ).fetchone()
                if row is None:
                    break
                db.execute("DELETE FROM pending WHERE id = ?", (row[0],))
                total -= row[1]
                dropped += 1
        return dropped

    def batch(self, limit: int = 100) -> list[tuple[int, str, str]]:
        with self.lock, closing(self._connect()) as db, db:
            return db.execute(
                "SELECT id, event_time, message FROM pending ORDER BY id LIMIT ?",
                (limit,),
            ).fetchall()

    def remove(self, ids: list[int]) -> None:
        if not ids:
            return
        with self.lock, closing(self._connect()) as db, db:
            db.executemany("DELETE FROM pending WHERE id = ?", ((item,) for item in ids))

    def count(self) -> int:
        with self.lock, closing(self._connect()) as db, db:
            return int(db.execute("SELECT COUNT(*) FROM pending").fetchone()[0])


class SyslogForwarder:
    def __init__(self, args: argparse.Namespace, spool: DiskSpool):
        self.args = args
        self.spool = spool
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name="syslog-forwarder", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def notify(self) -> None:
        self.wake.set()

    def close(self, timeout: float) -> None:
        self.stop.set()
        self.wake.set()
        self.thread.join(timeout=max(0, timeout))

    def _send_batch(self, rows: list[tuple[int, str, str]]) -> None:
        context = ssl.create_default_context(cafile=self.args.ca_file)
        if bool(self.args.client_cert) != bool(self.args.client_key):
            raise ValueError("--client-cert und --client-key muessen gemeinsam gesetzt sein")
        if self.args.client_cert:
            context.load_cert_chain(self.args.client_cert, self.args.client_key)
        with socket.create_connection(
            (self.args.syslog_host, self.args.syslog_port), timeout=self.args.timeout
        ) as sock:
            with context.wrap_socket(sock, server_hostname=self.args.syslog_host) as secure:
                for _, event_time, message in rows:
                    secure.sendall(encode_syslog(
                        self.args.hostname, self.args.app_name, message, event_time
                    ))

    def _run(self) -> None:
        delay = 1.0
        while not self.stop.is_set() or self.spool.count():
            rows = self.spool.batch()
            if not rows:
                self.wake.wait(0.5)
                self.wake.clear()
                continue
            try:
                self._send_batch(rows)
                self.spool.remove([row[0] for row in rows])
                delay = 1.0
            except (OSError, ssl.SSLError, ValueError) as exc:
                print(f"Syslog-Weiterleitung fehlgeschlagen; Puffer bleibt erhalten: {exc}",
                      file=sys.stderr, flush=True)
                if self.stop.is_set():
                    return
                self.stop.wait(delay)
                delay = min(delay * 2, 30.0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Startet einen Prozess und sendet stdout/stderr per Syslog/TLS."
    )
    parser.add_argument("--hostname", required=True, help="muss hostname oder Alias der Zielkonfiguration sein")
    parser.add_argument("--syslog-host", required=True)
    parser.add_argument("--syslog-port", type=int, default=6514)
    parser.add_argument("--app-name", default="llama-server")
    parser.add_argument("--spool", type=Path, required=True)
    parser.add_argument("--max-spool-mib", type=int, default=10)
    parser.add_argument("--ca-file")
    parser.add_argument("--client-cert")
    parser.add_argument("--client-key")
    parser.add_argument("--timeout", type=float, default=3.0)
    parser.add_argument("--shutdown-wait", type=float, default=5.0)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("nach -- muss der zu startende Prozess folgen")
    if args.max_spool_mib < 1:
        parser.error("--max-spool-mib muss mindestens 1 sein")
    if args.timeout <= 0:
        parser.error("--timeout muss groesser 0 sein")
    if bool(args.client_cert) != bool(args.client_key):
        parser.error("--client-cert und --client-key muessen gemeinsam gesetzt sein")

    spool = DiskSpool(args.spool, args.max_spool_mib * 1024 * 1024)
    forwarder = SyslogForwarder(args, spool)
    forwarder.start()
    dropped = spool.append("lokal-llm-dashboard: Prozess wird gestartet")
    if dropped:
        print(f"Spool-Grenze erreicht; {dropped} Zeile(n) verworfen.", file=sys.stderr)
    forwarder.notify()

    process: subprocess.Popen | None = None
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert process.stdout is not None
        for line in process.stdout:
            dropped = spool.append(line.rstrip("\r\n"))
            if dropped:
                print(f"Spool-Grenze erreicht; {dropped} Zeile(n) verworfen.", file=sys.stderr)
            forwarder.notify()
        exit_code = process.wait()
        spool.append(f"llama-server beendet (Exit-Code {exit_code})")
        forwarder.notify()
        return exit_code
    except KeyboardInterrupt:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        return 130
    except OSError as exc:
        spool.append(f"Prozessstart fehlgeschlagen: {exc}")
        forwarder.notify()
        print(f"Prozess konnte nicht gestartet werden: {exc}", file=sys.stderr)
        return 127
    finally:
        forwarder.close(args.shutdown_wait)


if __name__ == "__main__":
    raise SystemExit(main())
