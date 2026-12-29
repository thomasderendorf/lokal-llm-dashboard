# Datenquellen und Sender

## Syslog

Syslog ueber TCP ist der Transport fuer originale Logzeilen.
Standardmaessig bindet der Entwicklungs-Empfaenger nur an Loopback. Fuer
Produktivbetrieb sind TLS gemaess RFC 5425, Senderauthentisierung und eine
gezielte Firewall-Freigabe erforderlich.

### Windows

`scripts/windows/start-server-papa.example.bat` zeigt eine einzelne
Startdatei mit eingebettetem PowerShell-Sender. Der Sender liest die
llama.cpp-Logdatei und fragt den lokalen `/slots`- und `/metrics`-Endpunkt ab.
Er sendet authentisierte Log-Batches und Metrik-Snapshots ueber HTTPS. Windows
PowerShell ist Bestandteil von Windows 11; zusaetzliche Python-Pakete werden
nicht benoetigt. Das Push-Token wird einmalig interaktiv eingegeben und DPAPI-
geschuetzt fuer dasselbe Windows-Konto gespeichert.

Die Startdatei setzt eine erreichbare HTTPS-Dashboard-Adresse, das passende
Zielmodell und den zugehoerigen SHA-256-Zertifikat-Fingerabdruck voraus. Sie
startet den llama.cpp-Router mit den angegebenen lokalen Startparametern. Der
Sender greift nicht in laufende Prozesse ein. Die BAT ist ein Beispiel und
muss vor Nutzung mit der vorhandenen Aufgabenplanung praktisch geprueft werden.

### Linux

Die llama-server-Instanzen laufen im LXC als systemd-Units. Zu pruefen ist,
ob journald direkt an den Syslog-Empfaenger weiterleitet oder ob ein lokaler
Forwarder benoetigt wird. Es wird keine zentrale SSH-Abfrage verwendet.

## Slot-Telemetrie

llama.cpp bietet eine Slots-Schnittstelle; je nach Build/Startoption muss sie
mit `--slots` aktiviert sein. Der lokale `metrics_agent` fragt den eigenen
Server ab und pusht alle zwei Sekunden eine validierte Momentaufnahme per
HTTPS an die Dashboard-API. Der Dashboard-Server fragt keine LLM-Schnittstelle
direkt ab. Der Agent normalisiert Slot-Status, Kontext, Prompt-/Cache-Zaehler
und die in `next_token[].n_decoded` enthaltenen Ausgabezaehler. Durchsatz
wird aus aufeinanderfolgenden Momentaufnahmen berechnet, soweit die
llama.cpp-Antwort die benoetigten Zaehler enthaelt.

Fuer Router-Builds muss der Modellname als Query-Parameter an `/slots` und
`/metrics` uebergeben werden. Live-Prefill-Fortschritt und Abschlussraten
koennen zusaetzlich aus den jeweiligen llama.cpp-Logmeldungen gewonnen werden,
wenn der Build die Slot-Zaehler nicht waehrend der Verarbeitung aktualisiert.

## Geraeteerkennung

Ein Host muss zuerst in der privaten Zielkonfiguration zugelassen sein.
Danach koennen eingehende Logmeldungen Modellname, Dienst und Instanzstatus
ergaenzen. Eine Syslog-Meldung allein darf keine beliebigen neuen Zielhosts
automatisch freischalten.
