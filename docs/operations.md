# Betrieb und Datenschutz

- Die HTTP-API bleibt standardmaessig auf Loopback. Der optionale native
  HTTPS-Listener nimmt authentisierte Metrik- und Log-Pushes im LAN entgegen;
  dabei gelten die IPv4-Zulassungsliste und das Push-Token.
- HTTP-Pushes sind ausschliesslich von Loopback erlaubt. LAN-Pushes muessen
  HTTPS mit einem vertrauenswuerdigen oder angehefteten Serverzertifikat nutzen.
- Der Syslog-Empfaenger bleibt standardmaessig auf Loopback. Fuer entfernte
  Windows-Sender wird die authentisierte HTTPS-Log-API statt unverschluesseltem
  Syslog/TCP verwendet.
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
- Logzeilen koennen auch von Sendern im LAN kommen. HTTPS-Zertifikat,
  Quellnetz-Zulassung und Push-Token muessen daher gemeinsam eingerichtet sein.
- Wird das Dashboard-Zertifikat neu erzeugt, muss `start-server-windows.bat
  --configure` erneut ausgefuehrt werden, damit der lokal gemerkte SHA-256-
  Fingerabdruck aktualisiert wird. Die lokale Senderkonfiguration und der
  DPAPI-geschuetzte Token gehoeren nicht in Git.
- Die erste lokale Entwicklungsinstanz darf keine LAN-Schnittstellen oeffnen.
