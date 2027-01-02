# lokal-llm-dashboard

Lokales Dashboard für llama.cpp-Server. Logs kommen ausschließlich per Syslog;
Modellmetriken werden zentral vom Dashboard über HTTP(S) per Pull erfasst.

## Datenfluss und Betrieb

- Syslog/TCP oder Syslog/TLS empfängt unveränderte Logmeldungen.
- Ein Dashboard-Scheduler fragt `/slots` und `/metrics` je Modellroute eines
  aktivierten Ziels ab. Ziel-URL und optionale Authentisierung stehen in
  `config/targets.toml`.
- Die Weboberfläche liest gespeicherte Metriken und Logs. LPCache-Statistiken
  werden unabhängig davon lesend von der konfigurierten LPCache-API abgerufen.
- Der Scheduler läuft unabhängig von Browsern. Standardintervall: 15 Sekunden;
  OFFLINE wird nach zwei aufeinanderfolgenden Abruffehlern angezeigt.

Die lokale Zielkonfiguration kann aus `config/targets.example.toml` erstellt
werden. Sie enthält nur Platzhalter. Zugangsdaten werden ausschließlich über
eine Umgebungsvariable referenziert (`api_key_env`); niemals als TOML-Wert
eintragen.

## Lokal starten

Voraussetzung: Python 3.11 oder neuer.

```sh
test -e config/targets.toml || cp config/targets.example.toml config/targets.toml
test -e .dev.env || cp .dev.env.example .dev.env
PYTHONPATH=src python -m dashboard.dev
```

Dashboard: <http://127.0.0.1:8000>. Die lokale Vorschau verwendet standardmäßig
Live-Daten; der Schalter wechselt bewusst zur lokalen statischen Datenbank.
Live-Dashboard- und LPCache-Endpunkte werden ausschließlich lesend abgefragt.
`.dev.env`, `config/targets.toml` und Datenbankdateien werden nicht versioniert.

## Docker

Für das eigenständige Container-Image, Installation mit Compose, persistente
SQLite-Daten, HTTPS/LPCache-Optionen, Updates und Rollback siehe
[Docker-Betrieb und GHCR](docs/docker.md).

`LLD_ALLOWED_IPV4_CIDRS` steuert die IPv4-Zulassungsliste der HTTP-Oberfläche;
standardmäßig ist nur Loopback erlaubt. Die Anwendungssperre ersetzt keine
Firewall. Für entfernte llama-server muss ausschließlich die Verbindung vom
Dashboard zu den konfigurierten Pull-Endpunkten möglich sein.

## Windows llama-server

`scripts/windows/start-llama-server.example.bat` zeigt ein lokales llama-server-
Setup mit Syslog-Agent. Die Beispielwerte sind Platzhalter und müssen lokal
angepasst werden. Der Agent überträgt Logs per Syslog; der Dashboard-Server
fragt Metriken selbst ab. Der llama-server-Slots-Endpunkt muss mit `--slots`
aktiviert und vom Dashboard erreichbar sein.

## Konfiguration

| Variable | Standard | Zweck |
|---|---:|---|
| `LLD_HOST` | `127.0.0.1` | HTTP-Bind-Adresse |
| `LLD_PORT` | `8000` | HTTP-Port |
| `LLD_ALLOWED_IPV4_CIDRS` | `127.0.0.1/32` | IPv4-CIDR-Zulassungsliste |
| `LLD_SYSLOG_HOST` | `127.0.0.1` | Syslog-Bind-Adresse |
| `LLD_SYSLOG_PORT` | `5514` | Syslog-Port |
| `LLD_DATABASE` | `data/dashboard.sqlite3` | SQLite-Datenbank |
| `LLD_TARGETS` | `config/targets.toml` | Zielkonfiguration |
| `LLD_PULL_INTERVAL` | `15` | Metrik-Pull-Intervall in Sekunden |
| `LLD_UI_REFRESH_INTERVAL` | `2` | Browser-Aktualisierung in Sekunden |
| `LLD_HTTPS_HOST` / `LLD_HTTPS_PORT` | deaktiviert / `8443` | Optionaler HTTPS-Listener |
| `LLD_HTTPS_CERT` / `LLD_HTTPS_KEY` | nicht gesetzt | PEM-Zertifikat und Schlüssel |
| `LLD_LPCACHE_URL` | nicht gesetzt | LPCache-Basis-URL |
| `LLD_SYSLOG_TLS_CERT` / `LLD_SYSLOG_TLS_KEY` | nicht gesetzt | Syslog-TLS-Zertifikat und Schlüssel |
| `LLD_SYSLOG_CLIENT_CA` | nicht gesetzt | CA für verpflichtende Syslog-Client-Zertifikate |

## Tests

```sh
PYTHONPATH=src python -m unittest discover tests/
```

## Grenzen der llama.cpp-Telemetrie

`GET /slots` liefert Slot- und Tokenzähler, aber keine KV-Cache-Speicherbelegung
in Bytes oder llama.cpp-Buildversion. Die dokumentierte b13865-Gauge
`llamacpp:prompt_cache_disk_bytes` erscheint getrennt als hostweite Größe des
Disk-Cache-Verzeichnisses, niemals pro Modell. Ein Wert allein belegt nicht,
dass Disk-Cache-Nutzung aktiviert ist. Weitere Grenzen stehen in
`docs/data-sources.md`.
