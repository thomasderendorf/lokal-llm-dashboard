# Betrieb und Datenschutz

- Die HTTP-API bleibt standardmaessig auf Loopback. LAN-Betrieb benoetigt
  einen TLS-Reverse-Proxy mit Zugangsschutz sowie Syslog/TLS.
- Syslog ohne Client-Zertifikate durch Firewall auf die bekannten Sender
  begrenzen; die Syslog-Hostname-Angabe ist nicht kryptografisch beweiskraeftig.
- Bei aktivierter Client-CA ist jeder von dieser CA ausgestellte Client
  zugelassen. Zertifikate daher nur fuer vertrauenswuerdige Sender ausstellen.
- Den Metrik-Push nur mit einem zufaelligen Token uebertragen; Token nicht in
  Git oder Beispielkonfiguration ablegen.
- Logzeilen koennen sensible Betriebsdetails enthalten und werden unveraendert
  gespeichert. Vor dem Weiterleiten pruefen, dass die Ziel-Logstufe keine
  Chat-Prompts oder Antworten protokolliert. Speicherung und Aufbewahrung
  begrenzen.
- Vor Live-Ausrollung definierte Aufbewahrung, Backups, TLS-Zertifikate,
  Firewall-Regeln und Wiederanlaufverhalten festlegen.
- Die erste lokale Entwicklungsinstanz darf keine LAN-Schnittstellen oeffnen.
