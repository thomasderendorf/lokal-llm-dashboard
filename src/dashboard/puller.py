"""Sequential, host-scoped pull collection for configured model routes."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import tomllib
from dataclasses import dataclass
from urllib.parse import quote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from dashboard.config import Settings
from dashboard.metrics_agent import SlotNormalizer
from dashboard.storage import utc_now

logger = logging.getLogger("lokal-llm-dashboard.puller")
DEFAULT_SLOTS_PATH = "/slots"
PULL_TIMEOUT_SECONDS = 5.0
MAX_PULL_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_MODELS_PER_HOST = 64
OFFLINE_FAILURE_THRESHOLD = 2
DISK_CACHE_METRIC = "llamacpp:prompt_cache_disk_bytes"
PROMETHEUS_SAMPLE = re.compile(
    rf"^{re.escape(DISK_CACHE_METRIC)}(?:\{{([^{{}}]*)\}})?\s+"
    r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)(?:\s+\d+)?$"
)


@dataclass(frozen=True)
class PullModel:
    id: str
    name: str
    route_model: str


@dataclass(frozen=True)
class PullTarget:
    id: str
    url: str
    models: tuple[PullModel, ...]
    health_path: str | None = None
    api_key_env: str | None = None


def load_target_config(path) -> list[dict]:
    if not path.exists():
        return []
    with path.open("rb") as config_file:
        return tomllib.load(config_file).get("targets", [])


def is_safe_endpoint_path(value: object) -> bool:
    if not isinstance(value, str) or not value.startswith("/") or value.startswith("//"):
        return False
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        return False
    if "\\" in value or "%" in value or "//" in value:
        return False
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment or parsed.path != value:
        return False
    if re.fullmatch(r"/[A-Za-z0-9._~/-]*", value) is None:
        return False
    return all(segment not in {".", ".."} for segment in value.split("/"))


def parse_pull_target(item: dict) -> PullTarget | None:
    target_id, url = str(item.get("id", "")), item.get("url")
    try:
        parsed = urlparse(url) if isinstance(url, str) else None
        port = parsed.port if parsed else None
    except ValueError:
        return None
    if (
        parsed is None or parsed.scheme not in {"http", "https"} or not parsed.hostname
        or "@" in parsed.netloc or parsed.username or parsed.password
        or (port is not None and not 1 <= port <= 65535)
        or parsed.query or parsed.fragment
    ):
        return None
    health_path = item.get("health_path")
    if health_path is not None and not is_safe_endpoint_path(health_path):
        return None
    models_config = item.get("models")
    if not isinstance(models_config, list) or not 1 <= len(models_config) <= MAX_MODELS_PER_HOST:
        return None
    models, ids = [], set()
    for model in models_config:
        if not isinstance(model, dict):
            return None
        model_id, name, route = model.get("id"), model.get("name"), model.get("route_model")
        if (not isinstance(model_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", model_id)
                or model_id in ids or not isinstance(name, str) or not name.strip()
                or not isinstance(route, str) or not route or len(route) > 200
                or any(ord(c) < 0x20 or ord(c) == 0x7f for c in route)):
            return None
        ids.add(model_id)
        models.append(PullModel(model_id, name.strip(), route))
    api_key_env = item.get("api_key_env")
    if api_key_env is not None:
        if (
            not isinstance(api_key_env, str)
            or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", api_key_env) is None
            or parsed.scheme != "https"
        ):
            return None
    return PullTarget(target_id, url.rstrip("/"), tuple(models), health_path, api_key_env)


class RejectRedirectHandler(HTTPRedirectHandler):
    """Do not forward credentials to any redirect destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request: Request, timeout: float, token: str | None = None):
    if token:
        # urllib's default redirect handler can replay Authorization at a new URL.
        return build_opener(RejectRedirectHandler).open(request, timeout=timeout)
    return urlopen(request, timeout=timeout)


def fetch_json(url: str, timeout: float, token: str | None = None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with open_request(Request(url, headers=headers), timeout, token) as response:
        body = response.read(MAX_PULL_RESPONSE_BYTES + 1)
    if len(body) > MAX_PULL_RESPONSE_BYTES:
        raise ValueError(f"Response from {url} exceeds size limit")
    return json.loads(body)


def fetch_text(url: str, timeout: float, token: str | None = None) -> str:
    headers = {"Accept": "text/plain; version=0.0.4"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with open_request(Request(url, headers=headers), timeout, token) as response:
        body = response.read(MAX_PULL_RESPONSE_BYTES + 1)
    if len(body) > MAX_PULL_RESPONSE_BYTES:
        raise ValueError(f"Response from {url} exceeds size limit")
    return body.decode("utf-8")


def parse_host_disk_cache_bytes(text: str) -> float | None:
    """Return the single unlabeled sample only when Prometheus declares a gauge."""
    declarations = []
    samples = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# TYPE "):
            fields = line.split()
            if len(fields) >= 3 and fields[2] == DISK_CACHE_METRIC:
                declarations.append(fields[3] if len(fields) == 4 else None)
        elif (
            line == DISK_CACHE_METRIC
            or line.startswith(f"{DISK_CACHE_METRIC} ")
            or line.startswith(f"{DISK_CACHE_METRIC}{{")
        ):
            match = PROMETHEUS_SAMPLE.fullmatch(line)
            if not match or match.group(1) is not None:
                return None
            samples.append(match.group(2))
    if declarations != ["gauge"] or len(samples) != 1:
        return None
    try:
        value = float(samples[0])
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


class MetricsScheduler:
    def __init__(self, store, settings: Settings | None = None):
        self.store, self.settings = store, settings or Settings.from_env()
        self.interval, self.timeout = self.settings.pull_interval, PULL_TIMEOUT_SECONDS
        self.normalizers: dict[str, SlotNormalizer] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lifecycle_lock = threading.Lock()

    def start(self):
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self.run_forever, name="metrics-puller", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 2.0):
        with self._lifecycle_lock:
            self._stop.set()
            thread = self._thread
            if thread is not None:
                thread.join(timeout=timeout)
                if not thread.is_alive() and self._thread is thread:
                    self._thread = None

    def run_forever(self):
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                logger.exception("Pull cycle failed")
            self._stop.wait(self.interval)

    def run_once(self):
        try:
            items = load_target_config(self.settings.targets)
        except (OSError, tomllib.TOMLDecodeError):
            logger.exception("Could not read target configuration %s", self.settings.targets)
            return
        ids, routes = set(), set()
        for item in items:
            if not item.get("enabled", True):
                continue
            target = parse_pull_target(item)
            if target is None or target.id in ids:
                logger.error("Target %s has invalid pull configuration", item.get("id", ""))
                continue
            ids.add(target.id)
            models = [m for m in target.models if (target.id, m.id) not in routes]
            if len(models) != len(target.models):
                logger.error("Target %s has duplicate model identity", target.id)
                continue
            routes.update((target.id, m.id) for m in models)
            self.poll_target(target)

    def poll_target(self, target: PullTarget):
        token = os.getenv(target.api_key_env) if target.api_key_env else None
        failures, source_count = [], 0
        if target.health_path:
            try:
                fetch_json(target.url + target.health_path, self.timeout, token)
                self.store.record_host_contact(target.id, None)
            except Exception as exc:
                self.store.record_host_failure(target.id, f"{type(exc).__name__}: {exc}")
                return
        for model in target.models:
            key = f"{target.id}/{model.id}"
            selector = quote(model.route_model, safe="")
            try:
                slots = fetch_json(f"{target.url}/slots?model={selector}", self.timeout, token)
                instances = self.normalizers.setdefault(key, SlotNormalizer()).normalize(slots, model.name)
                snapshot = {"schema_version": 2, "target_id": target.id, "model_id": model.id,
                            "model": model.name, "observed_at": utc_now(), "instances": instances,
                            "metrics": {}}
                self.store.add_metrics(key, snapshot)
                self.store.record_source_contact(key, "slots", None)
                source_count += 1
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                failures.append(error)
                self.store.record_source_failure(key, "slots", error)
            try:
                exposition = fetch_text(
                    f"{target.url}/metrics?model={selector}", self.timeout, token
                )
                self.store.record_host_disk_cache_bytes(
                    target.id, parse_host_disk_cache_bytes(exposition)
                )
                # Metrics exist, but no per-model mapping is exposed until each
                # series' semantics and model scope are verified.
                self.store.record_source_unavailable(key, "metrics", "Model-scoped metrics not verified")
                source_count += 1
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                failures.append(error)
                self.store.record_host_disk_cache_bytes(
                    target.id, None, "error"
                )
                self.store.record_source_failure(key, "metrics", error)
        if target.health_path:
            return
        if source_count:
            self.store.record_host_contact(target.id, failures[0] if failures else None)
        else:
            error = failures[0] if failures else "No configured sources completed"
            self.store.record_host_failure(target.id, error)
