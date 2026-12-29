"""Lokaler Entwicklungsstart mit optionalem Live-API-Proxy."""

import os
from pathlib import Path


def load_local_live_url() -> None:
    env_file = Path(__file__).resolve().parents[2] / ".dev.env"
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        key, separator, value = line.partition("=")
        if separator and key.strip() in {"LLD_DEV_LIVE_URL", "LLD_DEV_LPCACHE_URL"}:
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def main() -> None:
    load_local_live_url()
    os.environ["LLD_DEV_MODE"] = "1"
    os.environ["LLD_HOST"] = "127.0.0.1"
    os.environ.setdefault("LLD_PORT", "8000")
    os.environ["LLD_SYSLOG_PORT"] = "0"
    os.environ["LLD_ALLOWED_IPV4_CIDRS"] = "127.0.0.1/32"

    from dashboard.app import run

    run()


if __name__ == "__main__":
    main()
