# Datenquellen

## Syslog

Syslog über TCP oder TLS ist der Transport für originale Logzeilen.
Standardmäßig bindet der Entwicklungs-Empfänger nur an Loopback. Für entfernte
Sender sind TLS, vertrauenswürdige Client-Zertifikate und eine gezielte
Firewall-Freigabe vorgesehen. Der bestehende Agent kann lokale Prozessausgaben
per Syslog weiterleiten.

## Modelltelemetrie

Der Dashboard-Scheduler fragt `/slots?model=<route_model>` und
`/metrics?model=<route_model>` seriell für jede konfigurierte Modellroute ab.
Die Query wird URL-kodiert; Host, Basis-URL und Endpunktpfade bleiben fest.
Das Standardintervall beträgt 15 Sekunden, der Timeout je Anfrage 5 Sekunden.
Ein `[[targets]]` beschreibt einen Syslog-Host; mindestens ein
`[[targets.models]]` darunter enthält `id`, `name` und `route_model`.
Optionale `health_path` und `api_key_env` gelten hostweit.

### Bestätigtes llama.cpp-Schema

Für llama.cpp Build **b13865** beschreibt die
[Builddokumentation für den Server](https://github.com/ggml-org/llama.cpp/blob/b13865/tools/server/README.md)
`GET /slots` als JSON-Array. Ein Slot kann unter anderem `id`,
`is_processing`, `n_ctx`, `n_prompt_tokens`,
`n_prompt_tokens_processed`, `n_prompt_tokens_cache`, `n_decoded` und
`next_token[].n_decoded` liefern. Der Normalizer bildet diese Felder auf
Slot-ID, Zustand, Kontext-, Prompt-, Cache- und generierte Tokenwerte ab.

Diese API liefert keine belegte KV-Cache-Speicherbelegung in Bytes und keine
Buildversion im Slotobjekt. `n_prompt_tokens_cache`
ist ein Tokenzähler und kein Speichermaß. Obwohl b13865 Cache-Startoptionen
wie `--cache-disk` unterstützt, lässt sich daraus keine Laufzeitbelegung oder
Cache-Nutzung ableiten. Das Dashboard weist diese Werte daher nicht aus.
Versionen werden nicht aus Startargumenten oder Speicherwerten geraten.

Aus der `/metrics`-Antwort wird ausschließlich
`llamacpp:prompt_cache_disk_bytes` als hostweite Größe des Disk-Cache-
Verzeichnisses verarbeitet, wenn die Antwort die Familie als `gauge` deklariert
und genau einen unlabeled, endlichen, nichtnegativen Wert enthält. Wert,
Prüfzeitpunkt und Quellenstatus werden getrennt vom Modell-Snapshot gespeichert.
Fehlende oder ungültige Familien sowie Abruffehler gelten als nicht verfügbar.
Die Größe kann Dateien mehrerer Modelle umfassen und wird niemals einem Modell
zugeordnet oder auf Modellkarten angezeigt. Ein Wert von null ist ein echter
Messwert, aber kein Beleg, dass Disk-Cache-Nutzung aktiviert ist. `--cache-disk`
erfordert `--cache-ram`; aus einem Startpreset ohne sichtbares
`--cache-ram` lässt sich die tatsächliche Aktivierung nicht ableiten.

Andere Metrikfamilien werden nicht gespeichert oder angezeigt, solange HELP,
TYPE und Quellsemantik nicht autoritativ verifiziert sind.

LPCache-Statistiken stammen separat aus `GET /dashboard/api/stats`; sie sind
keine llama-server-Kennzahlen und werden nicht ohne Modellzuordnung auf
Targets verteilt.
