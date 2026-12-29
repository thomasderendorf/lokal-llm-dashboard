# Anforderungen

## Ziel

Ein eigenstaendiges, lokal betriebenes Dashboard fuer llama.cpp-Instanzen.
Das Projekt soll spaeter ohne private Standortdaten veroeffentlicht werden
koennen.

## Erste Ziele

- Zunaechst ein Windows- und ein Linux-basierter llama.cpp-Server.
- Die echten Hostnamen, Adressen und Ziel-IDs stehen ausschliesslich in der
  lokalen, ignorierten Konfiguration.
- Weitere Server werden erst nach expliziter Aufnahme konfiguriert.

## Funktionale Anforderungen

- Zielsysteme senden Logzeilen aktiv an das Dashboard.
- Originale Logzeile und Zeitstempel bleiben sichtbar.
- Linux- und Windows-Ausgaben sollen einheitlich darstellbar sein.
- llama.cpp-Slots und deren Status sollen als Live-Telemetrie erscheinen.
- Instanzen/Modelle sollen anhand eingehender Logs bzw. Meldungen erkannt
  werden; Ziele selbst werden explizit konfiguriert.
- Dashboard zeigt Verbindungs-/Datenalter pro Ziel und erlaubt Filter nach
  Ziel, Modell, Schweregrad und Zeitraum.
- Der Push-Metrik-Endpunkt muss authentisiert sein.

## Nicht-Ziele fuer den ersten Stand

- Kein zentrales SSH-/WinRM-Auslesen von Zielsystemen.
- Keine zentrale Erfassung von Chat-API-Anfragen oder Modellantworten.
- Syslog wird als Rohtext bewahrt; vor Aktivierung muss geprueft werden, dass
  die llama.cpp-Logstufe keine Chat-Inhalte protokolliert.
- Keine automatische Aufnahme beliebiger unbekannter LAN-Systeme.
- Kein Eingriff in die laufenden LLM-Server waehrend der lokalen Entwicklung.
