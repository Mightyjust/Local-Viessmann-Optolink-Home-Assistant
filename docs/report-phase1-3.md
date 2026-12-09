# Ergebnisbericht – Phase 1, 2 und lesender Teil von Phase 3

Stand: 2026-12-09

## Zusammenfassung

Das Optolink-USB-Kabel wird erkannt, die Heizung antwortet stabil über das **300/VS2-Protokoll**, die Geräte-ID ist **0x20C8** (Vitotronic 200 HO1 / Familie VPlusHO1 laut openv). Elf Datenpunkte wurden lesend abgefragt, 200 von 200 Abfragen im Stabilitätskurztest waren fehlerfrei. Es gab **keinen einzigen Schreibzugriff**.

## 1. Systeminformationen

Raspberry Pi 5 Model B (aarch64, 7,9 GiB RAM, 29 GB SD), Debian 13 trixie, Kernel 6.18.65, Python 3.13.5. Details: [system-analysis.md](system-analysis.md).

## 2. Erkanntes USB-Gerät

`1a86:7523` QinHeng CH340 (USB-seriell), Treiber `ch341`, keine Seriennummer.

## 3. Serieller Gerätepfad

`/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0` → `/dev/ttyUSB0`, Gruppe `dialout`, Benutzer ist Mitglied. Keine udev-Regel und keine Rechteänderung erforderlich.

## 4. Kommunikationsprotokoll

300 (VS2), 4800 Baud, 8E2. Init: `04`→`05`, `16 00 00`→`06`. Lesetelegramm `41 05 00 01 AAAA LL CRC`, Antwort `06 41 … CRC`. Rohmitschnitte: `probe-run-2.log`.

## 5. Identifizierte Heizungsregelung

Geräte-ID `0x20C8`, erweitert `20 C8 05 72` (HW 0x05, SW-Index 0x72). openv ordnet 0x20C8 der Vitotronic 200 (HO1) / VPlusHO1 zu (Vitoplus 300 / Vitoladens 300, Öl-Brennwert). Typenschild steht aus. Details: [device-identification.md](device-identification.md).

## 6. Erfolgreich gelesene Messwerte (Momentaufnahme 2026-12-09 ca. 19:00)

| Wert | Ergebnis |
|---|---|
| Außentemperatur (Tiefpass / gedämpft) | 0,4 °C / −0,7 °C |
| Kesseltemperatur | 70,5 °C (im Test 54,5–72,0) |
| Kesselsolltemperatur | 45,3 °C (später 62,4–62,5) |
| Speichertemperatur | 43,5 °C |
| Vorlauftemperatur M2 | 56,0 °C |
| Abgastemperatur | 60,5 °C |
| Brennerbetriebsstunden Stufe 1 | 20 901 750 s ≈ 5 806 h |
| Brennerstarts | 164 434 (Bedeutung fraglich, siehe unten) |

## 7. Verfügbare Datenpunkte

12 Einträge im Profil [`profiles/20c8-vplusho1.yaml`](../profiles/20c8-vplusho1.yaml), davon 11 getestet. Kompletter Katalog mit Status: [datapoints.md](datapoints.md). Für Brennerstatus, Pumpen, Sollwerte, Heizkurve, Störung und Betriebsmodus sind für ID 0x20C8 aktuell **keine** Adressen belegt.

## 8. Bekannte Einschränkungen

- Typenschild/Anlagenmodell nicht bestätigt; Zuordnung beruht auf openv.
- Speicher-2- und Rücklauffühler liefern 20,0 °C (vermutlich nicht vorhanden).
- `burner_starts`: 164 434 Starts bei 5 806 h wären ≈ 28 Starts/h – unplausibel hoch. Skalierung/Bedeutung am Display gegenprüfen.
- Anzahl Brennerstufen unbekannt (nur „Stufe 1" in der Liste).
- Kein 24-h-Stabilitätstest (nur ~4 Minuten, 200 Abfragen).
- Kesselsolltemperatur schwankte zwischen 45,3 und 62,5 °C; Ursache (Warmwasser-/Heizbetrieb) nicht zugeordnet.

## 9. Aufgetretene Fehler

- Keine Kommunikationsfehler in 200 + 13 Abfragen.
- `git` ist nicht installiert, `sudo` verlangt ein Passwort; das Ziel-Repository ist ohne Zugangsdaten nicht erreichbar. Daher ist noch nichts committet oder gepusht (siehe unten).

## 10. Durchgeführte Systemänderungen

Keine Systemkonfiguration geändert. Angelegt: `~/viessmann-local` (venv + `pyserial 3.5`), `~/optolink-ref` (Referenzquellen des Splitters, nicht im Repo).

## 11. Empfohlene Architektur

Siehe [architecture.md](architecture.md): eigene schlanke Protokollschicht (Variante B), YAML-Geräteprofile, ein Kommunikationsmanager mit Queue, Schreibzugriffe standardmäßig gesperrt. Splitter nur als Referenz.

## 12. Vorgeschlagene nächste Schritte

1. Foto des Typenschilds und der Reglerbezeichnung bereitstellen.
2. Fehlende Datenpunkte (Brennerstatus, Pumpen, Betriebsart, Sollwerte, Störung, Heizkurve) für ID 0x20C8 aus openv/vcontrold/Splitter-Wiki belegen und einzeln lesend testen; Werte mit dem Regler-Display abgleichen.
3. `burner_starts` am Display prüfen.
4. 24-h-Lesetest (`--repeat`).
5. Freigabe zur Entwicklung der Gateway-Anwendung (Phase 4) – danach Profil-Loader, Kommunikationsmanager, Cache, API.
6. Git-Zugang einrichten (siehe README).
