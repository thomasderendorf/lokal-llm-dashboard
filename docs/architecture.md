# Architektur

## Komponenten

1. **Web/API-Dienst**: Dashboard, REST-Endpunkte und SQLite-Speicher.
2. **Syslog/TCP-Empfaenger**: nimmt lokale gepushte Logzeilen entgegen und
   speichert die vollstaendige Nachricht inklusive Rohtext.
3. **Metrik-Push-API**: nimmt versionierte JSON-Meldungen mit Slot-Zustaenden
   entgegen. Ein optionaler HTTPS-Listener nimmt authentisierte Metrik- und
   Log-Batches von Zielsystemen im LAN an.
4. **Sender auf den Zielen**: liest nur lokal verfuegbare Quellen und sendet
   nach aussen. Der Dashboard-Dienst initiiert keine Verbindung zum LLM-Server.

## Sicherheitsgrenzen

- Standardmaessig nur Loopback-Bind-Adressen.
- Syslog-Hosts muessen in der privaten Zielkonfiguration stehen. Das ist
  zusaetzlich zu TLS keine kryptografische Senderauthentisierung.
- Syslog-TLS ist direkt unterstuetzt; eine konfigurierte CA erzwingt
  Client-Zertifikate. Die Zertifikatsidentitaet wird derzeit nicht an einen
  bestimmten konfigurierten Host gebunden; nur vertrauenswuerdige Sender-CA
  Zertifikate verwenden. LAN-Pushes nutzen den optionalen HTTPS-Listener mit
  Push-Token und Quellnetz-Zulassung.
- Keine Secrets oder privaten Zieladressen im Git-Repository.
- Syslog-Text wird als Text behandelt und HTML-kodiert angezeigt.
- Metrik-Payloads werden groessenbegrenzt und validiert.
- Unverschluesselte HTTP-Pushes sind nur von Loopback erlaubt.

## Speicherung

SQLite fuer den Einzelplatzbetrieb. Logs und Telemetrie erhalten getrennte
Tabellen. Der erste Stand behaelt hoechstens 50.000 Logzeilen bzw. 14 Tage
und nur den letzten Metrik-Snapshot je Ziel. Langzeitdiagramme folgen nach
Validierung der realen llama.cpp-Felder.

## Slot-Metriken

Die llama.cpp-Dokumentation beschreibt `GET /slots` als Quelle fuer den
aktuellen Zustand und verschiedene Slot-Metriken. Zielsystem-seitige Sender
koennen diese lokale Schnittstelle lesen und die benoetigten Felder pushen.
Die konkreten Felder werden gegen die tatsaechlich installierte llama.cpp-
Version validiert; API-Aenderungen muessen versioniert behandelt werden.

Das Push-Schema ist dashboard-eigen und entkoppelt sich damit von
Versionsunterschieden der llama.cpp-Antwort:

```json
{
  "schema_version": 1,
  "target": "llm-windows-01",
  "observed_at": "2026-12-29T09:00:00Z",
  "instances": [
    {
      "model": "beispiel-modell",
      "slot_id": 0,
      "state": "generating",
      "is_processing": true,
      "context_tokens": 32768,
      "prompt_tokens": 1200,
      "cached_tokens": 800,
      "generated_tokens": 24,
      "prompt_tokens_per_second": 450.0,
      "generation_tokens_per_second": 32.5
    }
  ]
}
```

Nicht alle Metriken muessen vorhanden sein. Der lokale Sender ordnet die
llama.cpp-Felder in dieses Schema ein; versionsabhaengige Quellfelder gehoeren
nicht in den Dashboard-Vertrag.

## Referenzen

- [llama.cpp Server-Dokumentation](https://github.com/ggml-org/llama.cpp/tree/master/tools/server)
- [RFC 5424: The Syslog Protocol](https://www.rfc-editor.org/rfc/rfc5424)
- [RFC 5425: Syslog over TLS](https://www.rfc-editor.org/rfc/rfc5425)
- [RFC 6587: Transmission of Syslog Messages over TCP](https://www.rfc-editor.org/rfc/rfc6587)
