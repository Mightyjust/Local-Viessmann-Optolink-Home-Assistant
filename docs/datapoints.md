# Datenpunktkatalog – Geräte-ID 0x20C8 (VPlusHO1)

Maschinenlesbare Fassung: [`profiles/20c8-vplusho1.yaml`](../profiles/20c8-vplusho1.yaml).
Stand: 2026-12-09. Alle Zugriffe waren **ausschließlich lesend**, ein Adressscan fand nicht statt.

## Statuswerte

| Status | Bedeutung |
|---|---|
| dokumentiert | Adresse stammt aus einer Quelle (openv-Wiki), wurde noch nicht abgefragt |
| getestet | Adresse abgefragt, Antwort gültig (CRC ok) und Wert plausibel |
| getestet (Wert fraglich) | Antwort gültig, Bedeutung/Skalierung nicht überzeugend belegt |
| ungetestet | bewusst noch nicht abgefragt |
| nicht unterstützt / unbekannt | nicht ermittelt |

## Kodierung

- Bytereihenfolge: little-endian. Temperaturen: vorzeichenbehaftet 16 Bit, Faktor 0,1 °C.
- Quelle aller Adressen: openv-Wiki, Seite „Adressen", Spalte *VPlusHO1*
  (<https://github.com/openv/openv/wiki/Adressen>).

## Getestete Datenpunkte (Lesezugriff)

| Interner Name | Anzeigename | Adresse | Länge | Typ / Skalierung | Einheit | Rohwert | Wert | Status | Hinweis |
|---|---|---|---|---|---|---|---|---|---|
| `device_id` | Geräte-ID | 0x00F8 | 2 | uint16 BE-Anzeige | – | `20 c8` | 0x20C8 | getestet | Familie VPlusHO1 |
| `device_id_ext` | Erweiterte Geräte-ID | 0x00F8 | 4 | 4 Byte | – | `20 c8 05 72` | HW 0x05, SW 0x72 | getestet | |
| `outside_temp_lowpass` | Außentemperatur (Tiefpass) | 0x5525 | 2 | int16 LE /10 | °C | `04 00` | 0,4 | getestet | plausibel (Dezember) |
| `outside_temp_damped` | Außentemperatur (gedämpft) | 0x5527 | 2 | int16 LE /10 | °C | `f9 ff` | −0,7 | getestet | plausibel |
| `flow_temp_m2` | Vorlauftemperatur M2 | 0x3900 | 2 | int16 LE /10 | °C | `30 02` | 56,0 | getestet | Heizkreis M2 |
| `boiler_temp_lowpass` | Kesseltemperatur (Tiefpass) | 0x0810 | 2 | int16 LE /10 | °C | `c1 02` | 70,5 | getestet | schwankt zwischen 54,5 und 72,0 °C im Test |
| `dhw_temp_lowpass` | Speichertemperatur (Tiefpass) | 0x0812 | 2 | int16 LE /10 | °C | `b3 01` | 43,5 | getestet | Warmwasserspeicher vermutet |
| `dhw2_temp_lowpass` | Speichertemperatur 2 (Tiefpass) | 0x0814 | 2 | int16 LE /10 | °C | `c8 00` | 20,0 | getestet (Wert fraglich) | vermutlich kein Fühler (Platzhalter 20,0) |
| `flue_gas_temp_lowpass` | Abgastemperatur (Tiefpass) | 0x0816 | 2 | int16 LE /10 | °C | `5d 02` | 60,5 | getestet | plausibel |
| `return_temp_lowpass` | Rücklauftemperatur 17A (Tiefpass) | 0x0818 | 2 | int16 LE /10 | °C | `c8 00` | 20,0 | getestet (Wert fraglich) | vermutlich kein Fühler |
| `boiler_setpoint` | Kesselsolltemperatur | 0x555A | 2 | int16 LE /10 | °C | `c5 01` | 45,3 | getestet | änderte sich im Test (62,4–62,5 °C) |
| `burner_starts` | Brennerstarts | 0x088A | 4 | uint32 LE | – | `52 82 02 00` | 164 434 | getestet (Wert fraglich) | ergibt rechnerisch ≈ 28 Starts/h, mittlere Laufzeit ≈ 127 s je Start; Bedeutung ist am Display gegenzuprüfen |
| `burner_runtime_stage1` | Brennerbetriebsstunden Stufe 1 | 0x0886 | 4 | uint32 LE, Sekunden | s | `76 ef 3e 01` | 20 901 750 s ≈ 5 806 h | getestet | stieg im Test um 8 s (Brenner meist aus) |

## Dokumentiert, noch nicht getestet

| Interner Name | Anzeigename | Adresse | Länge | Hinweis |
|---|---|---|---|---|
| `operating_mode_a1m1` | Aktuelle Betriebsart A1M1 | 0x2500 | 22 (laut Wiki) | ungewöhnliche Länge – vor Abfrage Struktur klären |

## Nicht in der openv-Liste für VPlusHO1 enthalten (bisher nicht abgefragt)

Brennerstatus, Pumpenzustände, Warmwasser-Solltemperatur, Raum-Solltemperaturen (normal/reduziert), Heizkurve (Neigung/Niveau), Störungsstatus, Betriebsmodus-Selektor. Diese Adressen sind für ID 0x20C8 **nicht** belegt. Sie dürfen weder aus anderen Gerätefamilien geraten noch gescannt werden. Weiteres Vorgehen: gezielte Recherche in openv/vcontrold-Gerätedaten und der Splitter-Wiki; gegebenenfalls mit Vitosoft-Abgleich oder Display-Vergleich.

## Plausibilitätsprüfung

- Alle 200 Abfragen des Stabilitätstests (25 Durchläufe × 8 Adressen, ~4 min) lieferten gültige, CRC-geprüfte Antworten, 0 Fehler (`probe-stability-short.log`).
- Temperaturen liegen im physikalisch sinnvollen Bereich; Kesselwerte veränderten sich im Test nachvollziehbar (Abkühlung).
- Offen: Skalierung/Bedeutung von `burner_starts`.

## Ergänzung 0.1.0

Das Profil `profiles/20c8-vplusho1.yaml` enthält jetzt 32 Datenpunkte (30 aktiv). Neu gegenüber der ersten Liste: Anlagenschema (0x7700, Wert 4 = Heizkreis M2 mit Warmwasser, kein Heizkreis A1), Anlagentyp (0x7701), Pumpen (0x7660 intern, 0x7665 Heizkreis M2, 0x6513 Speicherladung, 0x6515 Zirkulation), Betriebsart M2 (0x3323), Raumsolltemperaturen M2 (0x3306/0x3307), Warmwasser-Soll (0x6300), Heizkurve (0x37D3/0x37D4), Reglerzeit (0x088E), Brennerstarts (0x088A), Laufzeit in Sekunden (0x0886).

Nicht verfügbar an dieser Anlage (abgeschaltet): zweiter Warmwassersensor 0x0814, Rücklauf 0x0818. Als Diagnose geführt und nicht für Anzeige oder Automationen gedacht: 0x55DE/0x55DD (Brennerstufen, Bedeutung unklar), 0x08A7, 0x7574 (Ölzähler des Reglers, liest 0), 0x3500, 0x5527.

Offen und am Regler-Display gegenzuprüfen:
- `burner_starts` (rechnerisch etwa 28 Starts je Stunde, auffällig hoch)
- Bedeutung der Betriebsart-Codes 0 bis 4 (Beschriftung im Profil ist ungeprüft)
- `room_setpoint_reduced_m2` liest an der echten Heizung 3 °C; die Adresse oder Einheit ist noch nicht bestätigt

Alle Datenpunkte stehen auf `write.verified: false`.

## Abgleich mit dem Regler-Display (2026-12-09)

Per Foto bestätigt: Raum-Soll normal 22 °C, Raum-Soll reduziert 3 °C, Warmwasser-Soll 55 °C, Heizkurve Neigung 1,2 und Niveau 3 K, Betriebsprogramm „Heizen und Warmwasser“ (Code 2), Brennerbetriebsstunden 5806 h (Zähler 0x0886), Vorlauf, Warmwasser-Ist, Außentemperatur, Kessel- und Abgastemperatur sowie Pumpenzustände. Das Display bietet nur drei Betriebsprogramme (Heizen und Warmwasser, Nur Warmwasser, Abschaltbetrieb); die Codes 3 und 4 (dauernd reduziert/normal) bleiben unbestätigt. Brennerstarts zeigt das Display nicht an, der Zähler 0x088A bleibt „Wert fraglich“. Ein Typenschild gibt es an der Anlage nicht.

Zeitprogramme laut Display: Heizung HK2 Mo bis So 15:30 bis 22:00 Normal, Warmwasser Mo bis So 02:30 bis 08:00 Ein. Sie werden vom Gateway weder gelesen noch geschrieben.

Schreibzugriff bestätigt für `room_setpoint_normal_m2` (siehe write-test-plan.md).

## Zeitprogramme (nur lesend)

Je Programm und Wochentag ein Datenpunkt mit 8 Byte: vier Ein/Aus-Paare, Byte = Stunde * 8 + Minute / 10, `0xFF` = unbenutzt. Adressen: Heizung M2 ab 0x3000, Warmwasser ab 0x2100, jeweils plus 8 je Tag, Montag zuerst. Gelesen (docs/probe-run-5-schedules.log) und mit dem Display verglichen: Heizung HK2 Mo bis So 15:30 bis 22:00, Warmwasser Mo bis So 02:30 bis 08:00. Das Zirkulationsprogramm ist am Display nicht geprüft. Die Reihenfolge der Wochentage folgt der openv-Konvention; weil an dieser Anlage alle Tage gleich sind, ist sie nicht unabhängig bestätigt. 0x2000 (A1M1) und 0x3100 liefern ebenfalls Werte, gehören aber nicht zu den hier gezeigten Programmen.

Schreiben von Zeitprogrammen ist nicht implementiert. Es würde einen eigenen, sorgfältig begrenzten Test brauchen.

Hinweis: Die Anlage hat keine Zirkulationspumpe und kein Zirkulationsprogramm (am Display nicht vorhanden). Die Adressen 0x2200 ff. und 0x6515 werden nicht mehr gelesen.

## Ölverbrauch: Düsendurchsatz

Gerät: Vitoladens 300-W, Typ J3HA, modulierender Öl-Blaubrenner (Montage- und Serviceanleitung, Technische Daten). Die Anleitung nennt zwei Leistungsvarianten:

| | Variante 1 | Variante 2 |
|---|---|---|
| Nenn-Wärmeleistung 50/30 °C | 10,3 bis 19,3 kW | 10,3 bis 23,6 kW |
| Nenn-Wärmebelastung | 10,0 bis 18,7 kW | 10,0 bis 22,9 kW |

Bei etwa 10 kWh je Liter Heizöl ergibt das 1,0 bis 1,9 l/h beziehungsweise 1,0 bis 2,3 l/h. Der Brenner moduliert, ein fester Durchsatz ist nur ein Mittelwert. Die Förderleistung der Ölpumpe (24 l/h) ist nicht der Verbrauch. Vorläufiger Wert in der Konfiguration: 1,5 l/h (Schätzung, etwa 30 Prozent Unsicherheit). Die Variante ist nicht bekannt (kein Typenschild außen sichtbar). Kalibrierung mit zwei Tankständen steht aus, danach `consumption.calibration_factor` setzen.
