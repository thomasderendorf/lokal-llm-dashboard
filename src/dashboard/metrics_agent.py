"""Poll a local llama.cpp slots endpoint and push a normalized snapshot."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import ipaddress
import json
import os
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class SlotNormalizer:
    """Map versioned llama.cpp slot responses to the dashboard schema."""

    def __init__(self):
        self.previous: dict[tuple[str, int | str], tuple[str | int | None, float, int, int]] = {}

    def normalize(
        self, payload, model_name: str | None = None, now: float | None = None,
    ) -> list[dict]:
        slots = payload.get("slots", payload) if isinstance(payload, dict) else payload
        if not isinstance(slots, list):
            raise ValueError("Slots-Antwort muss eine Liste sein")
        now = time.monotonic() if now is None else now
        result = []
        for slot in slots[:64]:
            if not isinstance(slot, dict):
                continue
            timings = slot.get("timings") or {}
            if not isinstance(timings, dict):
                timings = {}
            next_token = slot.get("next_token") or []
            next_values = next_token[0] if isinstance(next_token, list) and next_token and isinstance(next_token[0], dict) else {}
            n_prompt = slot.get("n_prompt_tokens")
            n_processed = slot.get("n_prompt_tokens_processed")
            n_decoded = next_values.get("n_decoded", slot.get("n_decoded"))
            slot_id = slot.get("id", slot.get("id_slot", "unknown"))
            if not isinstance(slot_id, (int, str)):
                slot_id = str(slot_id)
            task_id = slot.get("id_task")
            rates_key = (str(model_name or ""), slot_id)
            prompt_rate = timings.get("prompt_per_second")
            generation_rate = timings.get("predicted_per_second")
            old = self.previous.get(rates_key)
            if old and old[0] == task_id and now > old[1]:
                elapsed = now - old[1]
                if isinstance(n_processed, (int, float)) and n_processed >= old[2]:
                    prompt_rate = (n_processed - old[2]) / elapsed
                if isinstance(n_decoded, (int, float)) and n_decoded >= old[3]:
                    generation_rate = (n_decoded - old[3]) / elapsed
            if isinstance(n_processed, (int, float)) and isinstance(n_decoded, (int, float)):
                self.previous[rates_key] = (task_id, now, int(n_processed), int(n_decoded))
            processing = bool(slot.get("is_processing", False))
            if not processing:
                state = "idle"
            elif isinstance(n_decoded, (int, float)) and n_decoded > 0:
                state = "generating"
            elif isinstance(n_prompt, (int, float)) and isinstance(n_processed, (int, float)) and n_processed < n_prompt:
                state = "prefill"
            else:
                state = "generating"
            result.append({
                "model": model_name or slot.get("model") or slot.get("model_alias") or "llama.cpp",
                "slot_id": slot_id,
                "task_id": task_id,
                "state": state,
                "is_processing": processing,
                "context_tokens": slot.get("n_ctx"),
                "prompt_tokens": n_prompt,
                "prompt_tokens_processed": n_processed,
                "cached_tokens": slot.get("n_prompt_tokens_cache"),
                "generated_tokens": n_decoded,
                "prompt_tokens_per_second": prompt_rate,
                "generation_tokens_per_second": generation_rate,
            })
        return result


def fetch_json(url: str, timeout: float, token: str | None = None) -> dict | list:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, headers=headers)
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def push_json(
    url: str, payload: dict, token: str, timeout: float,
    ca_file: str | None = None,
) -> None:
    parsed = urlsplit(url)
    loopback_http = False
    if parsed.scheme.lower() == "http" and parsed.hostname:
        if parsed.hostname.casefold() == "localhost":
            loopback_http = True
        else:
            try:
                address = ipaddress.ip_address(parsed.hostname)
                loopback_http = address.version == 4 and address.is_loopback
            except ValueError:
                pass
    if parsed.scheme.lower() != "https" and not loopback_http:
        raise ValueError("Dashboard-Push muss HTTPS oder HTTP auf IPv4-Loopback verwenden")
    body = json.dumps(payload, separators=(",", ":")).encode()
    request = Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    options = {"timeout": timeout}
    if parsed.scheme.lower() == "https":
        options["context"] = ssl.create_default_context(cafile=ca_file)
    with urlopen(request, **options) as response:
        if response.status not in (200, 202):
            raise RuntimeError(f"Dashboard antwortete mit HTTP {response.status}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="llama.cpp Slot-Push-Agent")
    parser.add_argument("--target-id", required=True)
    parser.add_argument(
        "--slots-url", action="append",
        help="lokale Slots-URL; mehrfach verwendbar fuer mehrere llama-server-Prozesse",
    )
    parser.add_argument(
        "--dashboard-url", required=True,
        help="HTTPS-URL oder HTTP-URL auf IPv4-Loopback zu /api/v1/metrics",
    )
    parser.add_argument(
        "--model-name", action="append",
        help="optionales Modell-Label, in derselben Reihenfolge wie --slots-url",
    )
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--timeout", type=float, default=3.0)
    parser.add_argument("--dashboard-ca-file", help="interne CA-Datei; Standard ist der System-Truststore")
    parser.add_argument("--slots-token-env", default="LLAMA_API_KEY")
    parser.add_argument("--push-token-env", default="LLD_PUSH_TOKEN")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.interval < 0.5:
        raise SystemExit("--interval darf nicht kleiner als 0.5 Sekunden sein")
    slots_urls = args.slots_url or ["http://127.0.0.1:9931/slots"]
    model_names = args.model_name or []
    if len(model_names) > len(slots_urls):
        raise SystemExit("pro --model-name muss eine entsprechende --slots-url existieren")
    push_token = os.getenv(args.push_token_env)
    if not push_token:
        raise SystemExit(f"Umgebungsvariable {args.push_token_env} fehlt")
    slots_token = os.getenv(args.slots_token_env)
    normalizer = SlotNormalizer()
    while True:
        try:
            instances = []
            for index, slots_url in enumerate(slots_urls):
                slots = fetch_json(slots_url, args.timeout, slots_token)
                model_name = model_names[index] if index < len(model_names) else None
                instances.extend(normalizer.normalize(slots, model_name))
            instances = instances[:64]
            payload = {
                "schema_version": 1,
                "target": args.target_id,
                "observed_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "instances": instances,
            }
            push_json(
                args.dashboard_url, payload, push_token, args.timeout,
                ca_file=args.dashboard_ca_file,
            )
        except (HTTPError, URLError, TimeoutError, ValueError, RuntimeError, OSError, TypeError) as exc:
            print(f"Slot-Push fehlgeschlagen; naechster Versuch folgt: {exc}", flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
