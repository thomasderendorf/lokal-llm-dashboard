# Anforderungen

## Ziel

Eigenständiges, lokal betriebenes Dashboard für llama.cpp-Instanzen ohne
standortspezifische Daten im Repository.

## Funktion

- Zielsysteme senden Logzeilen per Syslog; Originaltext und Zeitstempel bleiben
  erhalten.
- Das Dashboard erfasst Modelltelemetrie zentral per Pull von konfigurierten
  llama-server-Endpunkten. Ein Browser ist dafür nicht erforderlich.
- Targets haben eindeutige IDs; gleichnamige Modelle auf unterschiedlichen
  Targets bleiben getrennt zugeordnet.
- Pullintervall ist standardmäßig 15 Sekunden und extern konfigurierbar.
- Erreichbarkeit und Datenalter werden angezeigt. OFFLINE folgt nach zwei
  aufeinanderfolgenden Abruffehlern; ein erfolgreicher Kontakt setzt zurück.
- Fehlende oder nicht belegte Backend-Metriken bleiben unbekannt.
- Ein Ausfall einer Datenquelle beeinträchtigt andere Targets und das Dashboard
  nicht.

## Datenschutz und Abgrenzung

- Keine zentrale Erfassung von Chat-API-Anfragen oder Modellantworten.
- Syslog bleibt Rohtext; die Ziel-Logstufe muss frei von Chat-Inhalten sein.
- Unbekannte LAN-Systeme werden nicht automatisch aufgenommen.
- Keine Änderungen an laufenden Zielsystemen im Rahmen lokaler Entwicklung.
