# Architektur

## Komponenten

- **Web/API-Dienst:** liefert die Oberfläche, `/api/v1/targets` und lesende
  Log-Endpunkte; speichert Logs und jeweils den letzten Slot-Snapshot je
  zusammengesetzter Host-/Modell-ID in SQLite.
- **Metrik-Puller:** ein Scheduler-Thread fragt aktivierte Targets sequenziell
  per HTTP(S) ab. Fehler eines Targets beeinträchtigen andere Targets nicht.
  Stoppen beendet keinen laufenden Netzwerkaufruf; ein erneuter Start wird
  unterdrückt, solange der alte Scheduler-Thread noch arbeitet.
- **Syslog-Empfänger:** nimmt unveränderte Logzeilen per TCP oder TLS entgegen.
- **Syslog-Agent:** leitet lokale Serverlogs an den Syslog-Empfänger weiter.

## Zielkonfiguration und Sicherheit

`config/targets.toml` definiert je Syslog-Host ein `[[targets]]`-Objekt mit
eindeutiger ID, Hostidentität, Aktivierung, Pull-Basis-URL und mindestens einem
verschachtelten `[[targets.models]]`-Eintrag (`id`, `name`, `route_model`).
Der Poller verwendet ausschließlich feste `/slots`- und `/metrics`-Pfade und
übergibt die Route kodiert als `model`-Queryparameter. Optionales
`api_key_env`-Wert benennt eine lokale Umgebungsvariable mit Bearer-Token; das
Token selbst steht nicht in der Datei. HTTP- und Syslog-Bind-Adressen sind
standardmäßig Loopback. Netzfreigaben und Firewall-Regeln bleiben Aufgabe der
Infrastruktur.

Syslog-Hostname und TLS-Client-Zertifikate begrenzen zugelassene Absender,
binden die Zertifikatsidentität derzeit aber nicht an einen konfigurierten Host.
Nur vertrauenswürdige Sender dürfen die Syslog-Verbindung erreichen. Logs
werden als Text behandelt und HTML-kodiert angezeigt.

## Speicherung und Status

Logs werden auf höchstens 50.000 Zeilen beziehungsweise 14 Tage begrenzt.
Pro Modell bleibt der letzte Slot-Snapshot erhalten. Health-Status und
Slots-/Metrikquellenfrische sind getrennt; nach zwei fehlgeschlagenen
Health-Zyklen wird ein Host OFFLINE. Ohne Health müssen alle Quellen für alle
Modelle in zwei Zyklen fehlschlagen. Einzelquellenfehler löschen keine
vorhandenen Snapshots.

## Slot-Schema

Der Puller normalisiert die Antwort von `GET /slots?model=...` in das Dashboard-interne
Snapshotformat. Fehlende Quellfelder bleiben unbekannt; diese API-Daten werden
nicht als Messwerte ergänzt oder extrapoliert. Details zu llama.cpp b13865
stehen in [Datenquellen](data-sources.md).
`/metrics`-Serien werden bis zum Nachweis von Semantik und eindeutigem
Modellscoping nicht auf Modellkarten abgebildet.

## Referenzen

- [llama.cpp Server-Dokumentation](https://github.com/ggml-org/llama.cpp/tree/master/tools/server)
- [RFC 5424: The Syslog Protocol](https://www.rfc-editor.org/rfc/rfc5424)
- [RFC 5425: Syslog over TLS](https://www.rfc-editor.org/rfc/rfc5425)
- [RFC 6587: Transmission of Syslog Messages over TCP](https://www.rfc-editor.org/rfc/rfc6587)
