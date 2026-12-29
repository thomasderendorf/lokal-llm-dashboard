# Arbeitsregeln fuer lokal-llm-dashboard

- Sprache in Dokumentation und Benutzeroberflaeche: Deutsch.
- Dieses Projekt ist eigenstaendig; standortspezifische IPs, Hostnamen,
  Zugangsdaten und Zertifikate gehoeren nicht in Git.
- Vor jeder Aenderung Anforderungen und bestehende Struktur pruefen.
- Entwicklung und Vorschau finden auf dem Software-Lab-Host im lokalen
  Dashboard-Checkout statt. Die produktive Instanz bleibt bis zum vereinbarten
  Abschluss unangetastet.
- Live-Vorschauen werden im bereits laufenden grafischen Chromium des
  Entwicklungsrechners geöffnet und für die gemeinsame Sichtprüfung dort
  belassen; nur eine URL bereitzustellen genügt nicht.
- Fuer Entwicklung und Vorschau duerfen die laufend aktualisierten Live-Metriken
  und Logs des Dashboards lesend verwendet werden. Zugangsdaten und
  standortspezifische Verbindungsdaten gehoeren nicht in Git.
- Das lokale Entwicklungsdashboard wird mit `PYTHONPATH=src python -m
  dashboard.dev` gestartet. Der Datenmodus ist standardmaessig Live; Statisch
  wird nur ueber den lokalen Schalter bewusst ausgewaehlt. Im Live-Modus duerfen
  die Dashboard-GET-Endpunkte fuer Ziele/Metriken und Logs ueber den lokalen
  Proxy sowie LPCaches Statistik-Endpunkt `GET /dashboard/api/stats` direkt
  lesend abgefragt werden. Die LPCache-Basis-URL steht ausschliesslich in der
  ignorierten `.dev.env`; keine Schreibaufrufe oder Chat-API-Abfragen.
  Keine Datenbankkopien erstellen. `LLD_DEV_MODE` wird auf 901 nicht aktiviert.
- Ziel und bei Bedarf Mockup werden zuerst gemeinsam abgestimmt. Danach gilt
  ein bestaetigter Arbeitsplan fuer Umsetzung, Tests und den abschliessenden
  Rollout auf 901. Zwischenfreigaben sind nicht noetig, solange Umfang und
  Vorgehen unveraendert bleiben; bei echten Unklarheiten oder einer
  Umfangsaenderung wird angehalten und nachgefragt.
- Fuer Entwicklungs- und Funktionstests duerfen ohne weitere Rueckfrage
  begrenzte Testaufrufe an die verfuegbaren LLMs gesendet werden. Dabei keine
  privaten oder produktiven Nutzerdaten verwenden.
- Aenderungen an Live-Systemen und Rollouts erfolgen erst nach Freigabe des
  Arbeitsplans und erfolgreicher Pruefung.
- Tests fuer Parser, API und Konfiguration bei jeder passenden Aenderung
  ausfuehren.
- Aenderungen je Vorhaben gebuendelt abschliessen und als einen Commit
  vorbereiten. Die uebergeordnete Commit-Bestaetigungsregel bleibt gueltig.
- Roh-Logzeilen nicht verwerfen oder ungefragt umformulieren. Speicherung und
  Anzeige muessen die eingegangene Meldung erhalten.
- Keine Chat-API-Anfragen oder Modellantworten zentral abfragen. Logzeilen
  werden absichtlich unveraendert gespeichert; Zielsysteme muessen so
  konfiguriert sein, dass ihre Logs keine Chat-Inhalte enthalten.
- Neue Abhaengigkeiten begruenden und in `pyproject.toml` eintragen.
