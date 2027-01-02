from dataclasses import dataclass
import ipaddress
import os
from pathlib import Path


def parse_ipv4_networks(value: str) -> tuple[ipaddress.IPv4Network, ...]:
    networks = []
    for entry in value.split(","):
        entry = entry.strip()
        if not entry:
            continue
        network = ipaddress.ip_network(entry, strict=True)
        if network.version != 4:
            raise ValueError(f"Nur IPv4-Netze sind erlaubt: {entry}")
        networks.append(network)
    return tuple(networks)


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    allowed_ipv4_cidrs: tuple[ipaddress.IPv4Network, ...] = (
        ipaddress.ip_network("127.0.0.1/32"),
    )
    syslog_host: str = "127.0.0.1"
    syslog_port: int = 5514
    database: Path = Path("data/dashboard.sqlite3")
    targets: Path = Path("config/targets.toml")
    https_host: str | None = None
    https_port: int = 8443
    https_cert: Path | None = None
    https_key: Path | None = None
    dev_mode: bool = False
    dev_live_url: str | None = None
    lpcache_url: str | None = None
    dev_lpcache_url: str | None = None
    pull_interval: int = 15
    ui_refresh_interval: int = 2

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            host=os.getenv("LLD_HOST", "127.0.0.1"),
            port=int(os.getenv("LLD_PORT", "8000")),
            allowed_ipv4_cidrs=parse_ipv4_networks(
                os.getenv("LLD_ALLOWED_IPV4_CIDRS", "127.0.0.1/32")
            ),
            syslog_host=os.getenv("LLD_SYSLOG_HOST", "127.0.0.1"),
            syslog_port=int(os.getenv("LLD_SYSLOG_PORT", "5514")),
            database=Path(os.getenv("LLD_DATABASE", "data/dashboard.sqlite3")),
            targets=Path(os.getenv("LLD_TARGETS", "config/targets.toml")),
            https_host=os.getenv("LLD_HTTPS_HOST"),
            https_port=int(os.getenv("LLD_HTTPS_PORT", "8443")),
            https_cert=Path(os.environ["LLD_HTTPS_CERT"]) if os.getenv("LLD_HTTPS_CERT") else None,
            https_key=Path(os.environ["LLD_HTTPS_KEY"]) if os.getenv("LLD_HTTPS_KEY") else None,
            dev_mode=os.getenv("LLD_DEV_MODE") == "1",
            dev_live_url=os.getenv("LLD_DEV_LIVE_URL"),
            lpcache_url=os.getenv("LLD_LPCACHE_URL"),
            dev_lpcache_url=os.getenv("LLD_DEV_LPCACHE_URL"),
            pull_interval=max(1, int(os.getenv("LLD_PULL_INTERVAL", "15"))),
            ui_refresh_interval=max(1, int(os.getenv("LLD_UI_REFRESH_INTERVAL", "2"))),
        )


settings = Settings.from_env()
