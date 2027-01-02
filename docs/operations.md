# Betrieb und Datenschutz

- Für Containerbetrieb gelten die Installations-, Netz-, Datensicherungs- und
  Updatehinweise in [Docker-Betrieb und GHCR](docker.md). Das Image läuft als
  UID/GID `10001`; persistente SQLite-Dateien und externe Targets liegen
  außerhalb des Images.
- HTTP- und Syslog-Listener binden standardmäßig an Loopback. Für entfernte
  Syslog-Sender TLS, vertrauenswürdige Client-Zertifikate und gezielte
  Firewall-Regeln verwenden.
- Für jede konfigurierte Modellroute ruft das Dashboard die Endpunkte
  `/slots?model=…` und `/metrics?model=…` per HTTP(S)-GET an der Host-Basis-URL
  ab. Wenn `health_path` konfiguriert ist, wird außerdem dieser Health-Endpunkt
  per GET abgefragt. Firewall und Netzwerk müssen diese Verbindungen vom
  Dashboard zu jedem konfigurierten llama-server erlauben; weitere
  llama-server-Verbindungen zum Dashboard sind für den Pull nicht erforderlich.
  Der Puller verwendet ausschließlich GET-Anfragen.
- Pull-URLs enthalten keine Zugangsdaten. Falls Authentisierung benötigt wird,
  verweist `api_key_env` auf eine lokal gesetzte Umgebungsvariable. Jedes Target
  mit `api_key_env` muss eine gültige HTTPS-URL mit regulärer
  Zertifikatsprüfung verwenden; authentifiziertes HTTP wird abgelehnt, damit
  Bearer-Tokens nicht unverschlüsselt übertragen werden. HTTP bleibt nur für
  Targets ohne Token zulässig.
- Werte in `secrets/targets.env` müssen einfache `KEY=WERT`-Zeilen ohne `$`,
  Anführungszeichen und Backticks sein: Compose wendet auf env_file-Werte die
  Dotenv-Interpolation an. Ein Token mit `$` wird verstümmelt, die
  Authentifizierung schlägt dann fehl (erkennbar an 401/403 der Target-API).
- Syslog-Hostname ist keine kryptografische Identität. Ohne Client-Zertifikate
  muss der Empfänger durch Firewall-Regeln auf bekannte Sender begrenzt sein.
- Logs werden unverändert gespeichert und können sensible Betriebsdetails
  enthalten. Vor dem Weiterleiten prüfen, dass keine Chat-Prompts oder
  Antworten protokolliert werden; Aufbewahrung begrenzen.
- LPCache-Statistiken werden nur über den vorgesehenen lesenden GET-Endpunkt
  abgerufen.
