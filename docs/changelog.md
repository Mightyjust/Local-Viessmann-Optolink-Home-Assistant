# Changelog

## 2026-12-09
- Systemanalyse Raspberry Pi 5 / Optolink-USB-Kabel (CH340) dokumentiert.
- Read-only-Probe `scripts/optolink_read_probe.py` hinzugefügt (300 und KW, nur Lese-Telegramme).
- Protokoll 300 und Geräte-ID 0x20C8 (VPlusHO1) ermittelt; elf Datenpunkte lesend getestet.
- Datenpunktkatalog, Geräteprofil `profiles/20c8-vplusho1.yaml`, Architekturbewertung und Ergebnisbericht erstellt.

## 0.1.0 (2026-12-09)
- Gateway: Optolink-Client mit Warteschlange, Retries, Reconnect, Statistik; Mock-Transport mit Geräte-Simulator.
- YAML-Profil 0x20C8 im neuen Schema (32 Datenpunkte, Gruppen, Heizkreis M2, Warmwasser).
- Dienste: Cache, Polling, abgeleiteter Brennerstatus, Verbrauchsberechnung mit persistentem Zähler, Verlauf im Speicher, Schreibpfad mit Freigabe, Read-back und Audit (standardmäßig aus).
- REST-API, WebSocket, Token-Authentifizierung.
- Browser-Dashboard (mobil und Desktop, hell und dunkel, lokale Schrift).
- 45 automatische Tests; systemd-Dienst (User-Variante ohne sudo, System-Variante mit Härtung).
- Erster Lesebetrieb an der echten Heizung: 62 von 62 Anfragen ohne Fehler, 52 MB RAM, unter 2 % CPU.
- Token lässt sich im Dashboard ändern (`POST /api/v1/token`), andere Sitzungen werden abgemeldet; 49 Tests.
- Home-Assistant-Integration `custom_components/viessmann_local` (Sensoren, Binärsensoren, Config-Flow mit Neu-Authentifizierung, Schreib-Entitäten nur bei Freigabe), HACS-Metadaten und Validierungs-Workflow. Noch nicht in einer echten HA-Instanz getestet.
- Demo-Betrieb nutzt eigene Zustandsdateien unter `data/demo/`.
- Erster Schreibtest an der echten Heizung (Raum-Soll normal 22, 23, 22): erfolgreich, zurückgelesen und am Display bestätigt. Datenpunkt im Profil freigegeben, Schreiben im Betrieb weiterhin aus. `writes.test_release` und `scripts/write_test.py` hinzugefügt.
- Display-Abgleich der Lesewerte dokumentiert.
- Schreibtest zweiter Block (Raum-Soll reduziert, Warmwasser-Soll, Heizkurve, Betriebsart 2 auf 1 auf 2): erfolgreich und am Display bestätigt; alle sechs Datenpunkte im Profil freigegeben, Betriebsart auf Code 1 und 2 begrenzt.
- Zeitprogramme per Lesezugriff gefunden (M2 Heizung 0x3000 plus 8 je Tag, Warmwasser 0x2100), Werte stimmen mit dem Display überein.
- Zeitprogramme lesbar: Typ `schedule` im Profil, `GET /api/v1/schedules`, Anzeige im Dashboard (Heizung M2, Warmwasser, Zirkulation). Tests angepasst (56).
- Zeitprogramme schreiben: `PUT /api/v1/schedules/{programm}/{tag}` mit Prüfung (max. 4 Fenster, aufsteigend, 10-Minuten-Raster) und Rücklesen. Warmwasser am Display getestet (Mittwoch, Sonntag mit zwei Fenstern) und freigegeben; Heizung M2 noch gesperrt. 58 Tests.
- Zeitprogramme Heizung M2 am Display getestet (Mittwoch, Sonntag mit zwei Fenstern) und freigegeben. Schreibzugriff im Betrieb eingeschaltet.
- Heizungsprogramm M2: alle sieben Tage lückenlos im ersten Fenster (15:30–22:00), per Gateway geschrieben und zurückgelesen.
- Betriebsart-Codes 0, 1, 2 am Display bestätigt und freigegeben; 3 und 4 sind „Externes Programm“ (Heizkreis steht still) und gesperrt.
- Party, Sparbetrieb und Party-Temperatur (`0x3308`) umgesetzt, am Display getestet und freigegeben. Dashboard: Steuern zeigt Party und Sparbetrieb.
- Ferienprogramm: Lesen, Dashboard-Formular und API `PUT /api/v1/holiday/{kreis}` (noch nicht am Gerät getestet).
- Protokoll der Zustandswechsel `data/state-changes.log`.
- Dashboard: neuer Tab „Zeiten“ mit Wochenübersicht (24-h-Balken je Tag) und Editor für Heizung M2 und Warmwasser (bis zu 4 Zeitfenster, 10-Minuten-Raster, Übernahme auf mehrere Tage, Bestätigung, Rücklesen). Zirkulation nur Anzeige. `GET /api/v1/schedules` meldet je Programm `writable`.
- Dashboard System: neuer Abschnitt „Prüfstand“ (was gelesen, am Display bestätigt und zum Schreiben freigegeben ist, was bewusst gesperrt oder noch offen ist), aus dem Geräteprofil abgeleitet. Testweise freigegebene Datenpunkte (`writes.test_release`) erscheinen getrennt als „Test läuft“. Datenpunktliste kennzeichnet freigegebene Schreibzugriffe.
- Ferienprogramm (Abreise-/Rückreisetag) am Display bestätigt und zum Schreiben freigegeben; lokale Testfreigabe entfernt.
- Zirkulation entfernt: Das Display der Anlage hat kein Zirkulationsmenü, es gibt keine Zirkulationspumpe. Zeitprogramm- und Pumpen-Datenpunkte (0x2200 ff., 0x6515) sind aus dem Profil, Dashboard und der HA-Integration verschwunden.
- Journal: Brennerstarts-Zähler wird mit Differenz protokolliert; kein falscher „an -> aus“-Eintrag mehr beim Dienststart. Lesewerte gegen das Display geprüft (siehe write-test-plan).
- Journal: Diagnose-Rohwerte (Brennerstufen, aktuelle Betriebsart M2, Party-/Sparzustand, Ferienstatus) werden bei Änderung protokolliert, um ihre Bedeutung aus dem Betrieb abzuleiten.
- Ölverbrauch: vorläufiger Düsendurchsatz 1,5 l/h (Schätzung aus den Technischen Daten, Kalibrierung mit Tankstand folgt).
- Lizenz: GPL-3.0 (`LICENSE`) in beiden Repositories. Integration 0.2.0 getaggt.
- Gateway 0.2.0, Integration 0.3.0: automatische Erkennung per mDNS (`discovery`, Abhängigkeit `zeroconf`). Das Gateway kündigt sich an, Home Assistant findet es und fragt nur den Token ab.
- Integration 0.4.0: `climate`-Entität (Heizkreis M2) und `water_heater`-Entität (Warmwasser), mit Tests.
- Integration 0.4.1: das manuelle Einrichtungsformular sucht im Netz nach dem Gateway und traegt Adresse und Port ein.
- Integration 0.4.2: eigenes Icon und Logo im Ordner `brand` der Integration.
- Integration 0.4.3: Dokumentations- und Issue-Link zeigen auf das Integrations-Repository.
