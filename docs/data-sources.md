# Datenquellen und Sender

## Syslog

Syslog ueber TCP ist der Transport fuer originale Logzeilen.
Standardmaessig bindet der Entwicklungs-Empfaenger nur an Loopback. Fuer
Produktivbetrieb sind TLS gemaess RFC 5425, Senderauthentisierung und eine
gezielte Firewall-Freigabe erforderlich.

### Windows

Die bereitgestellte BAT ist Ausgangsmaterial und wurde nicht veraendert. Die
Beispiel-BAT unter `scripts/windows/` startet llama.cpp ueber den Python-Agent.
Dieser nimmt stdout und stderr entgegen, sendet die Rohzeilen per Syslog/TLS
und haelt bei Empfaengerausfall einen lokalen SQLite-Spool von standardmaessig
bis zu 10 MiB. Bei vollem Puffer werden die aeltesten Zeilen verworfen.
Nach Verbindungsabbruch kann eine Batch erneut gesendet werden; die Zustellung
ist mindestens einmal, nicht exakt einmal. Der Agent braucht Python 3.11+.
Die Beispiel-BAT muss unter Windows noch praktisch getestet werden.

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

Fuer mehrere lokale llama-server-Prozesse werden mehrere `--slots-url`
Argumente uebergeben. Die passende Modellbezeichnung wird mit einem
gleichgeordneten `--model-name` konfiguriert; die Quelle `/slots` enthaelt
nicht zwingend einen Modellnamen.

## Geraeteerkennung

Ein Host muss zuerst in der privaten Zielkonfiguration zugelassen sein.
Danach koennen eingehende Logmeldungen Modellname, Dienst und Instanzstatus
ergaenzen. Eine Syslog-Meldung allein darf keine beliebigen neuen Zielhosts
automatisch freischalten.
