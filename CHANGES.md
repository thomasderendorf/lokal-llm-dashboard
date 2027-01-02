# Änderungen

## Unveröffentlicht

- Eigenständiges, unprivilegiertes Container-Image mit Healthcheck und Compose-
  Betriebsbeispiel ergänzt. Der Containerbetrieb erfordert Docker Compose ab
  Version 2.24. PR-CI prüft Änderungen; GHCR veröffentlicht nur
  nach erfolgreichen Tests bei strikt validierten SemVer-Tags ein
  versioniertes Image samt Digest, ohne `latest`. Installations-, SQLite-
  Übernahme-, Backup-, Update- und Rollback-Hinweise ergänzt. Build-Kontext
  schließt lokale Geheimnisse, Zertifikate und persistente Daten aus; optionale
  Target-Tokens werden zur Laufzeit aus einer geschützten Env-Datei injiziert.
  Compose wendet auf env_file-Werte die Dotenv-Interpolation an; die Werte in
  `secrets/targets.env` müssen daher einfache `KEY=WERT`-Zeilen ohne `$`,
  Anführungszeichen und Backticks sein.
  Healthcheck bleibt bei enger API-Allowlist lokal nutzbar; authentifizierte
  Pulls erfordern HTTPS mit Zertifikatsprüfung und folgen keinen Redirects;
  HTTP bleibt nur für anonyme Targets zulässig. Python-Basis und Build-Backend
  sind fest gepinnt.
- Der Container-Update-/Rollback-Smoke-Test setzt die Berechtigungen des
  synthetischen Testzertifikats und -schlüssels nach der Generierung auf 0644:
  `openssl req -keyout` erzeugt die `key.pem` mit Modus 0600, woran der
  unprivilegierte Container-Benutzer (UID 10001) beim Starten des HTTPS-
  Listeners scheitern würde. Nur Testinfrastruktur; keine Laufzeitänderung.
- Metrik-Erfassung auf zentralen Pull umgestellt; Targets konfigurieren ihre
  llama-server-Endpunkte und Pull-Abstände.
- Push-API, Push-Token-Konfiguration, Metrik-Push-Agent und Windows-HTTPS-
  Logsender entfernt. Logs werden ausschließlich per Syslog erfasst.
- **Breaking Change / Migration:** Bestehende Installationen müssen ihre
  Targets mit Host-Pull-URL und mindestens einer verschachtelten Modell-ID,
  Anzeigename und `route_model` konfigurieren. Das zuvor nur im Teilstand
  vorhandene flache Pull-Target-Schema wird nicht unterstützt. `LLD_PUSH_TOKEN` und
  der Windows-HTTPS-Logsender entfallen; Windows-Logs müssen per Syslog
  zugestellt werden. Nicht mehr benötigte Push-Token können aus dem
  Installationsbetrieb entfernt werden.
- Modellkarten zeigen den Offline-/Datenalter-Status. Nicht durch
  `GET /slots` gelieferte Cache-Speicher- oder Versionswerte werden nicht
  dargestellt.
- Modell-Pull fragt `/slots` und `/metrics` je fest konfigurierter Route seriell
  ab. Nicht verifizierte Metrikfamilien bleiben ausgeblendet; rohe Serien werden
  nicht gespeichert oder Modellkarten zugeordnet.
- Die dokumentierte llama.cpp-Gauge `llamacpp:prompt_cache_disk_bytes` wird bei
  gültiger HELP/TYPE- und Sample-Struktur ausschließlich als hostweite Größe des
  Disk-Cache-Verzeichnisses gespeichert und angezeigt. Fehlende oder ungültige
  Werte sind nicht verfügbar; die Anzeige behauptet keine Cache-Aktivierung.
