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
