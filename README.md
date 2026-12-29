# lokal-llm-dashboard

Lokales Dashboard fuer llama.cpp-Server. Die Anwendung ist als eigenstaendiges
Projekt angelegt und nimmt Daten entgegen, statt LLM-Server zentral auszulesen.

## Datenfluss

- Logzeilen werden vom jeweiligen Server aktiv per Syslog/TCP an den
  Syslog-Empfaenger gesendet.
- Slot-Telemetrie wird vom jeweiligen Server beziehungsweise einem lokalen
  Sender an `POST /api/v1/metrics` gepusht.
- Die Weboberflaeche liest gespeicherte Zielmetriken und Logs; LPCache-Statistiken
  werden fuer die Anzeige lesend vom konfigurierten LPCache-Endpunkt abgefragt.
- Das Beispielprofil zeigt je ein Windows- und Linux-Ziel; reale Ziele bleiben
  ausschliesslich in der lokalen, ignorierten Konfiguration.

Der HTTP-Empfaenger bindet standardmaessig nur an `127.0.0.1`. LAN-Betrieb
erfordert eine explizite Bind-Adresse und eine IPv4-CIDR-Zulassungsliste. Diese
Anwendungssperre ersetzt keine Firewall. HTTP und Syslog/TCP sind nicht fuer
ein nicht vertrauenswuerdiges Netz geeignet.

## Lokal starten

Voraussetzung: Python 3.11 oder neuer.

```sh
test -e config/targets.toml || cp config/targets.example.toml config/targets.toml
test -e .dev.env || cp .dev.env.example .dev.env
# In .dev.env LLD_DEV_LIVE_URL auf die lokale Live-Dashboard-URL setzen.
PYTHONPATH=src python -m dashboard.dev
```

Dashboard: <http://127.0.0.1:8000>. Im Entwicklungsstart ist der Datenmodus
standardmaessig „Live“; der Schalter oben rechts wechselt zwischen Live-API und
lokaler statischer Datenbank. Die Live-API und LPCache-Statistiken werden
ausschliesslich lesend abgefragt. Der Modus bleibt lokal im Browser gespeichert.
`.dev.env` enthaelt lokale Quell-URLs und wird nicht versioniert. Der
ausgelieferte Build verwendet immer die Live-Daten; der statische Datenmodus
steht nur lokal zur Verfuegung.

`LLD_ALLOWED_IPV4_CIDRS` ist eine kommaseparierte Liste von IPv4-Netzen in
CIDR-Schreibweise. Standardmaessig ist nur `127.0.0.1/32` zugelassen.
`0.0.0.0/0` erlaubt alle IPv4-Quellen. IPv6-Adressen werden abgewiesen.

Die Beispielkonfiguration enthaelt keine echten Ziele. `config/targets.toml`,
lokale Datenbankdateien und `.env` sind von Git ausgeschlossen.

## Sender

### Windows

`scripts/windows/start-server-windows.bat` ist eine einzelne Startdatei mit
eingebettetem PowerShell-Sender. Vor dem ersten Start legt
`start-server-windows.bat --configure` die PC-spezifischen Werte (Dashboard-URL,
Ziel-ID, Modell, Pfade, Startoptionen und Push-Token) im interaktiven Dialog
fest. Ein erneutes `--configure` zeigt die bisherigen Werte als Vorgabe; ein
einfacher Enter uebernimmt sie. Der SHA-256-Fingerabdruck des aktuellen
Dashboard-Zertifikats wird dabei per TLS-Handshake ermittelt und lokal gemerkt;
der Token wird DPAPI-geschuetzt abgelegt. Konfiguration und Token liegen
ausschliesslich unter `%LOCALAPPDATA%\lokal-llm-dashboard` und nicht in Git.

Beim normalen Start beendet die Startdatei standardmaessig einen bereits
laufenden `llama-server` und startet ihn mit den konfigurierten Pfaden neu; das
laesst sich im Dialog abschalten. Der Hintergrund-Sender liest die llama.cpp-
Logdatei und fragt lokal `/slots` sowie `/metrics` ab. Metriken und Log-Batches
werden mit Bearer-Token ueber HTTPS gesendet. Der Windows-Sender braucht keine
zusaetzlichen Python-Pakete.

### Slot-Telemetrie

Der lokale Agent fragt nur den eigenen llama.cpp-Slots-Endpunkt ab und sendet
eine normalisierte Momentaufnahme an die Dashboard-API. Der Dashboard-Push
muss HTTPS nutzen; HTTP ist ausschliesslich fuer IPv4-Loopback erlaubt:

```sh
LLD_PUSH_TOKEN='aus sicherer Quelle' PYTHONPATH=src \
python -m dashboard.metrics_agent \
  --target-id llm-windows-01 \
  --slots-url http://127.0.0.1:9931/slots \
  --dashboard-ca-file /pfad/zur/internen-ca.pem \
  --dashboard-url https://dashboard.example.invalid/api/v1/metrics
```

llama.cpp muss den Slots-Endpunkt bereitstellen (je nach Version/Startoption
`--slots`). Mehrere lokale Endpunkte werden mit wiederholten `--slots-url`
Argumenten in einem Ziel-Snapshot zusammengefasst; optionale `--model-name`
Argumente folgen in derselben Reihenfolge. Prompt-/Antworttexte und
API-Zugangstoken werden nicht in die Metrik-Payload uebernommen; Token-Zaehler
zur Slot-Telemetrie werden gesendet.

## Konfiguration

| Variable | Standard | Zweck |
|---|---|---|
| `LLD_HOST` | `127.0.0.1` | HTTP-Bind-Adresse |
| `LLD_PORT` | `8000` | HTTP-Port |
| `LLD_ALLOWED_IPV4_CIDRS` | `127.0.0.1/32` | Kommaseparierte IPv4-CIDR-Zulassungsliste fuer HTTP |
| `LLD_SYSLOG_HOST` | `127.0.0.1` | Syslog/TCP-Bind-Adresse |
| `LLD_SYSLOG_PORT` | `5514` | Syslog/TCP-Port |
| `LLD_DATABASE` | `data/dashboard.sqlite3` | SQLite-Datenbank |
| `LLD_TARGETS` | `config/targets.toml` | Zielkonfiguration |
| `LLD_PUSH_TOKEN` | nicht gesetzt | Bearer-Token fuer Metrik- und Log-Push |
| `LLD_HTTPS_HOST` | deaktiviert | HTTPS-Bind-Adresse fuer Pushes aus dem LAN |
| `LLD_HTTPS_PORT` | `8443` | HTTPS-Port |
| `LLD_HTTPS_CERT` / `LLD_HTTPS_KEY` | nicht gesetzt | PEM-Zertifikat und Schluessel aktivieren HTTPS |
| `LLD_LPCACHE_URL` | nicht gesetzt | LPCache-Basis-URL fuer Live-Statistiken und natives Dashboard |
| `LLD_SYSLOG_TLS_CERT` / `LLD_SYSLOG_TLS_KEY` | nicht gesetzt | PEM-Zertifikat und Schluessel aktivieren Syslog/TLS |
| `LLD_SYSLOG_CLIENT_CA` | nicht gesetzt | CA fuer verpflichtende Client-Zertifikate |

Ohne `LLD_PUSH_TOKEN` weisen die Push-Endpunkte Schreibzugriffe ab. LAN-Pushes
erfordern HTTPS; HTTP-Pushes sind nur von Loopback erlaubt. Der
Syslog-Empfaenger ist ohne TLS im Entwicklungsstand nur fuer lokale Tests
gedacht. Wenn Client-CA gesetzt ist, muessen Syslog-Sender ein Client-
Zertifikat vorweisen.

## Testen

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Datenformat und Grenzen

Der Empfaenger bewahrt die rohe Syslog-Nachricht auf. Die Zuordnung zu einem
konfigurierten Ziel geschieht anhand des Syslog-Hostnamens. Das Metrikformat
ist versioniert und enthaelt den Zielnamen sowie die Slot-Daten.

Die konkrete Weiterleitung aus den vorhandenen Linux-systemd-Units und die
praktische Erprobung der Windows-Beispiel-BAT stehen vor einem Live-Rollout
noch aus.
