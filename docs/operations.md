# Betrieb und Datenschutz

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
  verweist `api_key_env` auf eine lokal gesetzte Umgebungsvariable.
- Syslog-Hostname ist keine kryptografische Identität. Ohne Client-Zertifikate
  muss der Empfänger durch Firewall-Regeln auf bekannte Sender begrenzt sein.
- Logs werden unverändert gespeichert und können sensible Betriebsdetails
  enthalten. Vor dem Weiterleiten prüfen, dass keine Chat-Prompts oder
  Antworten protokolliert werden; Aufbewahrung begrenzen.
- LPCache-Statistiken werden nur über den vorgesehenen lesenden GET-Endpunkt
  abgerufen.
