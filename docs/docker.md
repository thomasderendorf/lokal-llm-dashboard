# Docker-Betrieb und GHCR

Das Image `ghcr.io/thomasderendorf/lokal-llm-dashboard` enthält Weboberfläche,
HTTP-API, zentralen Puller und TCP-Syslog-Empfänger. Der Prozess läuft ohne
Root-Rechte als UID/GID `10001`; es gibt weder Host-Netzwerk noch automatische
Änderungen an Dateirechten. Targets und SQLite-Datenbank bleiben außerhalb des
Images. Es werden keine Modell-, KV-, LPCache-Metadaten-, Docker-Socket- oder
Host-Log-Mounts benötigt.

## Installation

Voraussetzungen: Docker Engine, Docker Compose v2.24 oder neuer, ein öffentlich
verfügbares versioniertes GHCR-Image sowie eingehend freigegebene Ports nur für
die benötigten Clients. Das Dashboard fragt Targets und optional LPCache über
ausgehende HTTP(S)-GET-Anfragen ab.

1. Lege `compose.yaml` und ein `config`-Verzeichnis im Betriebsverzeichnis ab.
   Erstelle eine angepasste `config/targets.toml` anhand von
   [`targets.example.toml`](../config/targets.example.toml). URLs, Zugangsdaten
   und Zielnamen bleiben in der lokalen Datei. `api_key_env` enthält nur den
   Namen einer Umgebungsvariable, niemals den Tokenwert. Sobald `api_key_env`
   gesetzt ist, muss die Target-URL HTTPS mit gültigem Zertifikat verwenden;
   authentifiziertes HTTP wird abgelehnt, um eine Offenlegung des Bearer-Tokens
   zu vermeiden. HTTP ist nur für anonyme Targets zulässig.
2. Für Targets mit Bearer-Token erstelle die nur lokal verwendete Datei
   `secrets/targets.env` in einem nur für den Betreiber zugänglichen
   `secrets`-Verzeichnis mit Dateirechten `0600`:

   ```sh
   install -d -m 0700 secrets
   install -m 0600 /dev/null secrets/targets.env
   ```

   Trage die Zugangsdaten anschließend ausschließlich über den geschützten
   lokalen Secret-Workflow ein. Sie wird weder in das Image kopiert noch Teil
   des Build-Kontexts. Die Werte müssen einfache `KEY=WERT`-Zeilen ohne `$`,
   Anführungszeichen und Backticks sein: Compose wendet auf env_file-Werte die
   Dotenv-Interpolation an. Enthält ein Token ein `$`, wird der Wert
   verstümmelt und die Authentifizierung schlägt fehl (erkennbar an 401/403
   der Target-API). Beispiel mit einem ausschließlich synthetischen
   Platzhalter:

   ```dotenv
   LLD_TARGET_NODE_API_KEY=<hier-lokal-den-token-eintragen>
   ```

   In `config/targets.toml` muss der zugehörige Eintrag denselben Variablennamen
   referenzieren:

   ```toml
   api_key_env = "LLD_TARGET_NODE_API_KEY"
   ```

   Das optionale `env_file` ist für credential-lose Installationen nicht
   erforderlich. Compose injiziert die Werte als Container-Umgebungsvariablen;
   berechtigte Docker-Administratoren können diese über die Docker-API
   einsehen. Schütze daher Datei und Docker-Zugriff. Trage keine Tokenwerte in
   TOML, `.env`, Compose-Overrides, Build-Argumente oder CI ein. Bei Logs und
   Support-Ausgaben keine Umgebungsvariablen ausgeben.
3. Lege das persistente Datenverzeichnis mit der Laufzeit-UID an:

   ```sh
   install -d -o 10001 -g 10001 -m 0700 data
   ```

   Die Eigentümerschaft muss auf dem Host zur UID-Abbildung der Docker-Engine
   passen. Bei aktiviertem User-Namespace-Remapping ist die abgebildete Host-UID
   statt `10001` zu verwenden. Der Container korrigiert Host-Rechte nicht.
4. Lege eine nicht versionierte `.env` an. Beispielwerte sind an die eigene
   Docker-Netzwerk- und Client-Topologie anzupassen:

   ```dotenv
   DASHBOARD_IMAGE=ghcr.io/thomasderendorf/lokal-llm-dashboard:v1.2.3
   LLD_ALLOWED_IPV4_CIDRS=172.17.0.1/32
   ```

   `LLD_ALLOWED_IPV4_CIDRS` ist verpflichtend. Trage nur die IPv4-Adresse(n)
   oder Netze der tatsächlich vertrauenswürdigen Clients ein, so wie sie der
   Container sieht. Beispielsweise kann ein lokal aufrufender Host hinter
   Docker-NAT als Bridge-Gateway erscheinen. Ermittle die Quelle über die
   Netzwerkkonfiguration und Logs; öffne die API-Allowlist nicht pauschal.
   Standardmäßig bindet Compose die Host-Ports an `127.0.0.1`; ein Reverse
   Proxy kann dort terminieren. Bei einer anderen Topologie müssen Bind-Adresse,
   Allowlist und Firewall bewusst zusammenpassen. Die Anwendung akzeptiert
   weiterhin ausschließlich IPv4.
5. Starte den Dienst und prüfe Status und Healthcheck:

   ```sh
   docker compose up -d
   docker compose ps
   docker compose logs dashboard
   ```

   HTTP wird immer auf Container-Port `8000` gestartet; standardmäßig ist es
   lokal über `http://127.0.0.1:8000` veröffentlicht. `/healthz` liefert den
   Container-Healthcheck. `/healthz` ist ausschließlich über Loopback erreichbar
   und unabhängig von der Client-Allowlist; die übrigen API-Routen bleiben
   weiterhin geschützt. Syslog wird als TCP auf Container-Port `5514`
   angenommen und im Beispiel ebenfalls nur an die Host-Loopback-Adresse
   gebunden. Remote-Syslog benötigt eine gezielte Host-Bind-Adresse und
   Firewall-Freigabe. Syslog-Hostname ist keine kryptografische Identität;
   für nicht vertrauenswürdige Netze TLS mit Client-Zertifikaten konfigurieren.

Die HTTP-Allowlist ist eine Anwendungskontrolle und ersetzt keine Firewall.
Syslog-TLS ist unabhängig von HTTPS und unabhängig konfigurierbar.
Für Syslog-TLS ebenfalls den read-only Zertifikats-Mount in Compose aktivieren
und setzen:

```yaml
      LLD_SYSLOG_TLS_CERT: /run/certs/fullchain.pem
      LLD_SYSLOG_TLS_KEY: /run/certs/privkey.pem
      # Optional: nur Clients mit vertrauenswürdigem Zertifikat zulassen.
      LLD_SYSLOG_CLIENT_CA: /run/certs/client-ca.pem
```

### Optionales HTTPS

HTTP bleibt aktiv, auch wenn HTTPS eingeschaltet wird. Für HTTPS die Zertifikate
lokal ablegen und in `compose.yaml` den kommentierten Zertifikats-Mount sowie
`HTTPS_BIND_ADDRESS`-Portfreigabe aktivieren. Ergänze unter `environment`:

```yaml
      LLD_HTTPS_HOST: 0.0.0.0
      LLD_HTTPS_PORT: "8443"
      LLD_HTTPS_CERT: /run/certs/fullchain.pem
      LLD_HTTPS_KEY: /run/certs/privkey.pem
```

Der Zertifikats-Mount ist read-only. Port `8443` wird nur mit dem TLS-Listener
veröffentlicht. Zertifikate und private Schlüssel gehören nicht ins Image,
Repository oder Support-Logs.

### Optionales LPCache

Ohne `LLD_LPCACHE_URL` startet das Dashboard unverändert; die Statistik-API
meldet, dass keine LPCache-Quelle konfiguriert ist. Für LPCache die Variable
`LLD_LPCACHE_URL` auf dessen HTTP(S)-Basis-URL setzen. Es wird nur der lesende
Statistik-Endpunkt per GET abgefragt; es ist kein Mount erforderlich.

## SQLite, Migration und Backup

Die Compose-Datei bindet das Host-Verzeichnis `./data` nach `/data` ein und
verwendet `/data/dashboard.sqlite3`. Bei bestehenden Installationen kann die
vorhandene `data/dashboard.sqlite3` an genau diesem Pfad weiterverwendet werden.
`Store.initialize()` legt fehlende Tabellen/Indizes an und ergänzt bei älteren
Datenbanken die fehlende `logs.event_time`-Spalte. Vor dem ersten Containerstart
die Anwendung anhalten, eine Sicherung anfertigen und die Dateirechte für UID
`10001` (oder die User-Namespace-Abbildung) setzen. Beim Start gelten weiterhin
die aktuelle Aufbewahrung von höchstens 50.000 Logs beziehungsweise 14 Tagen;
ältere oder darüber hinausgehende Logzeilen werden beim Initialisieren entfernt.

Für ein konsistentes Datei-Backup Dashboard und Syslog-Sender anhalten, dann das
gesamte Datenverzeichnis einschließlich eventueller SQLite-WAL-Dateien sichern:

```sh
docker compose stop
cp -a data "data-backup-$(date +%Y%m%d-%H%M%S)"
docker compose start
```

Kopiere oder ersetze keine SQLite-Dateien während der Anwendung. Backups können
Logs mit sensiblen Betriebsdaten enthalten und müssen entsprechend geschützt
und aufbewahrt werden.

## Versionierte Updates und Rollback

GHCR-Releases werden nur für explizite `vMAJOR.MINOR.PATCH`-SemVer-Tags
(optional mit gültigem SemVer-Prerelease) veröffentlicht, nachdem CI-Tests
erfolgreich sind. Build-Metadaten mit `+` sind als Docker-Tag nicht zulässig.
Es gibt keinen `latest`-Tag.
Nach dem Veröffentlichen eines ersten Pakets muss dessen Sichtbarkeit in den
GitHub-Package-Einstellungen auf **Public** gestellt werden; danach den anonymen
Pull ohne Anmeldung prüfen. Das Workflow-Ergebnis enthält den Image-Digest.
Für reproduzierbare Updates kann `.env` statt eines Tags einen verifizierten
Digest referenzieren:

```dotenv
DASHBOARD_IMAGE=ghcr.io/thomasderendorf/lokal-llm-dashboard@sha256:<digest>
```

Für ein Update zunächst die Daten sichern, dann ein festes Release-Tag oder den
geprüften Digest in `.env` eintragen:

```sh
docker compose pull
docker compose up -d
docker compose ps
docker compose logs dashboard
```

Rollback ohne Datenbankschemaänderung: den vorherigen Image-Tag/Digest
wiederherstellen und `docker compose up -d` ausführen. Falls ein Release das
Schema so ändert, dass ältere Software die Datenbank nicht mehr lesen kann,
den Container anhalten, das gesamte `data`-Verzeichnis aus der Sicherung
wiederherstellen und erst dann mit dem vorherigen Image starten. Niemals eine
ältere Version mit einer möglicherweise inkompatiblen neueren Datenbank
erzwingen.

## Build-Pins

Das Image basiert auf dem unveränderlichen Multi-Arch-Digest von
`python:3.12.16-slim-trixie`; der PEP 517-Backend-Pin ist
`setuptools==75.8.0`. CI verwendet ebenfalls Python `3.12.16`; Paket- und
Image-Builds beziehen ihren Build-Backend-Pin aus `pyproject.toml`. Diese Pins
stabilisieren die deklarierten Build-Eingaben, sind aber keine Zusage
bitidentischer Image-Ergebnisse.
