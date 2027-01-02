import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(self.path.parent, 0o700)
        connection = sqlite3.connect(self.path, timeout=5)
        if os.name != "nt":
            os.chmod(self.path, 0o600)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def initialize(self) -> None:
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS logs (
                    id INTEGER PRIMARY KEY,
                    received_at TEXT NOT NULL,
                    event_time TEXT,
                    hostname TEXT NOT NULL,
                    app_name TEXT,
                    severity INTEGER,
                    message TEXT NOT NULL,
                    raw TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS logs_received_idx ON logs(received_at DESC);
                CREATE INDEX IF NOT EXISTS logs_host_idx ON logs(hostname, received_at DESC);
                CREATE TABLE IF NOT EXISTS metrics (
                    id INTEGER PRIMARY KEY,
                    received_at TEXT NOT NULL,
                    target TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS metrics_target_idx ON metrics(target, received_at DESC);
                CREATE TABLE IF NOT EXISTS target_states (
                    target TEXT PRIMARY KEY,
                    consecutive_failures INTEGER NOT NULL DEFAULT 0,
                    last_contact TEXT,
                    last_error TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS source_states (
                    target TEXT NOT NULL,
                    source TEXT NOT NULL,
                    consecutive_failures INTEGER NOT NULL DEFAULT 0,
                    last_success TEXT,
                    last_error TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(target, source)
                );
                CREATE TABLE IF NOT EXISTS host_metrics (
                    target TEXT PRIMARY KEY,
                    prompt_cache_disk_bytes REAL,
                    observed_at TEXT NOT NULL,
                    status TEXT NOT NULL
                );
                """
            )
            columns = {row["name"] for row in db.execute("PRAGMA table_info(logs)")}
            if "event_time" not in columns:
                db.execute("ALTER TABLE logs ADD COLUMN event_time TEXT")
            cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat(
                timespec="milliseconds"
            )
            db.execute("DELETE FROM logs WHERE received_at < ?", (cutoff,))
            db.execute(
                "DELETE FROM logs WHERE id NOT IN "
                "(SELECT id FROM logs ORDER BY id DESC LIMIT 50000)"
            )

    def add_log(
        self, hostname: str, app_name: str | None, severity: int | None,
        message: str, raw: str, event_time: str | None = None,
    ) -> int:
        with closing(self.connect()) as db, db:
            cursor = db.execute(
                """INSERT INTO logs(received_at, event_time, hostname, app_name, severity, message, raw)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (utc_now(), event_time, hostname, app_name, severity, message, raw),
            )
            row_id = int(cursor.lastrowid)
            if row_id % 500 == 0:
                cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat(
                    timespec="milliseconds"
                )
                db.execute("DELETE FROM logs WHERE received_at < ?", (cutoff,))
                db.execute(
                    "DELETE FROM logs WHERE id NOT IN "
                    "(SELECT id FROM logs ORDER BY id DESC LIMIT 50000)"
                )
            return row_id

    def recent_logs(
        self, limit: int = 100, hostname: str | None = None,
        app_name: str | None = None, severity_max: int | None = None,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 500))
        with closing(self.connect()) as db, db:
            conditions = []
            parameters: list[Any] = []
            if hostname:
                conditions.append("hostname = ?")
                parameters.append(hostname)
            if app_name:
                conditions.append("app_name = ?")
                parameters.append(app_name)
            if severity_max is not None:
                conditions.append("severity <= ?")
                parameters.append(severity_max)
            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            parameters.append(limit)
            rows = db.execute(
                f"SELECT * FROM logs {where} ORDER BY id DESC LIMIT ?", parameters
            ).fetchall()
            return [dict(row) for row in rows]

    def add_metrics(self, target: str, payload: dict[str, Any]) -> int:
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM metrics WHERE target = ?", (target,))
            cursor = db.execute(
                "INSERT INTO metrics(received_at, target, payload) VALUES (?, ?, ?)",
                (utc_now(), target, json.dumps(payload, separators=(",", ":"))),
            )
            return int(cursor.lastrowid)

    def latest_metrics(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT m.target, m.received_at, m.payload
                   FROM metrics m
                   JOIN (SELECT target, MAX(id) AS id FROM metrics GROUP BY target) latest
                   ON latest.id = m.id
                   ORDER BY m.target"""
            ).fetchall()
            return [
                {
                    "target": row["target"],
                    "received_at": row["received_at"],
                    "data": json.loads(row["payload"]),
                }
                for row in rows
            ]

    def target_states(self) -> dict[str, dict[str, Any]]:
        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT target, consecutive_failures, last_contact, last_error, updated_at
                   FROM target_states"""
            ).fetchall()
            return {
                row["target"]: {
                    "consecutive_failures": row["consecutive_failures"],
                    "last_contact": row["last_contact"],
                    "last_error": row["last_error"],
                    "updated_at": row["updated_at"],
                }
                for row in rows
            }

    def record_target_contact(self, target: str, error: str | None) -> None:
        """Successful reachability: reset failures, remember last contact.

        ``error`` may carry a non-fatal note (for example a failing /slots
        endpoint while /health still answers); ``None`` clears it.
        """
        now = utc_now()
        with closing(self.connect()) as db, db:
            db.execute(
                """INSERT INTO target_states(target, consecutive_failures, last_contact, last_error, updated_at)
                   VALUES (?, 0, ?, ?, ?)
                   ON CONFLICT(target) DO UPDATE SET
                     consecutive_failures = 0,
                     last_contact = excluded.last_contact,
                     last_error = excluded.last_error,
                     updated_at = excluded.updated_at""",
                (target, now, error, now),
            )

    def record_target_failure(self, target: str, error: str) -> None:
        """One failed fetch: increment the consecutive-failure counter."""
        now = utc_now()
        with closing(self.connect()) as db, db:
            db.execute(
                """INSERT INTO target_states(target, consecutive_failures, last_contact, last_error, updated_at)
                   VALUES (?, 1, NULL, ?, ?)
                   ON CONFLICT(target) DO UPDATE SET
                     consecutive_failures = consecutive_failures + 1,
                     last_error = excluded.last_error,
                     updated_at = excluded.updated_at""",
                (target, error, now),
            )

    def record_host_contact(self, target: str, error: str | None) -> None:
        self.record_target_contact(target, error)

    def record_host_failure(self, target: str, error: str) -> None:
        self.record_target_failure(target, error)

    def source_states(self) -> dict[str, dict[str, dict[str, Any]]]:
        with closing(self.connect()) as db, db:
            rows = db.execute("SELECT * FROM source_states").fetchall()
        result: dict[str, dict[str, dict[str, Any]]] = {}
        for row in rows:
            result.setdefault(row["target"], {})[row["source"]] = {
                    "consecutive_failures": row["consecutive_failures"],
                    "last_success": row["last_success"],
                    "last_error": row["last_error"],
                    "updated_at": row["updated_at"],
                }
        return result

    def _record_source(self, target: str, source: str, error: str | None) -> None:
        now = utc_now()
        with closing(self.connect()) as db, db:
            db.execute(
                """INSERT INTO source_states(target, source, consecutive_failures, last_success, last_error, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(target, source) DO UPDATE SET
                     consecutive_failures = CASE WHEN excluded.last_error IS NULL
                       THEN 0 ELSE source_states.consecutive_failures + 1 END,
                     last_success = CASE WHEN excluded.last_error IS NULL
                       THEN excluded.last_success ELSE source_states.last_success END,
                     last_error = excluded.last_error, updated_at = excluded.updated_at""",
                (target, source, 0 if error is None else 1,
                 now if error is None else None, error, now),
            )

    def record_source_contact(self, target: str, source: str, error: str | None) -> None:
        self._record_source(target, source, error)

    def record_source_failure(self, target: str, source: str, error: str) -> None:
        self._record_source(target, source, error)

    def record_source_unavailable(self, target: str, source: str, error: str) -> None:
        self._record_source(target, source, error)

    def record_host_disk_cache_bytes(
        self, target: str, value: float | None, status: str = "available",
    ) -> None:
        if status not in {"available", "unavailable", "error"}:
            raise ValueError("Invalid host metric status")
        if value is None and status == "available":
            status = "unavailable"
        if value is not None and status != "available":
            raise ValueError("A host metric value requires available status")
        with closing(self.connect()) as db, db:
            db.execute(
                """INSERT INTO host_metrics(
                     target, prompt_cache_disk_bytes, observed_at, status
                   ) VALUES (?, ?, ?, ?)
                   ON CONFLICT(target) DO UPDATE SET
                     prompt_cache_disk_bytes = excluded.prompt_cache_disk_bytes,
                     observed_at = excluded.observed_at,
                     status = excluded.status""",
                (target, value, utc_now(), status),
            )

    def host_metrics(self) -> dict[str, dict[str, Any]]:
        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT target, prompt_cache_disk_bytes, observed_at, status
                   FROM host_metrics"""
            ).fetchall()
            return {
                row["target"]: {
                    "prompt_cache_disk_bytes": row["prompt_cache_disk_bytes"],
                    "observed_at": row["observed_at"],
                    "status": row["status"],
                }
                for row in rows
            }
