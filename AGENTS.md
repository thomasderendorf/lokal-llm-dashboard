# Arbeitsregeln fuer lokal-llm-dashboard

- Sprache in Dokumentation und Benutzeroberflaeche: Deutsch.
- Dieses Projekt ist eigenstaendig; standortspezifische IPs, Hostnamen,
  Zugangsdaten und Zertifikate gehoeren nicht in Git.
- Vor jeder Aenderung Anforderungen und bestehende Struktur pruefen.
- Keine Live-Systeme aendern oder Dienste im LAN oeffnen, ohne einen
  gesonderten, bestaetigten Plan.
- Tests fuer Parser, API und Konfiguration bei jeder passenden Aenderung
  ausfuehren.
- Roh-Logzeilen nicht verwerfen oder ungefragt umformulieren. Speicherung und
  Anzeige muessen die eingegangene Meldung erhalten.
- Keine Chat-API-Anfragen oder Modellantworten zentral abfragen. Logzeilen
  werden absichtlich unveraendert gespeichert; Zielsysteme muessen so
  konfiguriert sein, dass ihre Logs keine Chat-Inhalte enthalten.
- Neue Abhaengigkeiten begruenden und in `pyproject.toml` eintragen.
