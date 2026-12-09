# Geräteidentifikation (Phase 3.2)

Stand: 2026-12-09. Rein lesende Abfragen, Rohdaten siehe `probe-run-2.log`.

## Ergebnis

| Eigenschaft | Wert | Quelle / Status |
|---|---|---|
| Optolink-Protokoll | **300 (VS2)** | getestet: `04` → `05`, `16 00 00` → `06`, danach Telegramme `41 …` mit CRC |
| Geräte-ID (0x00F8, 2 Byte) | `0x20C8` | getestet, Bytes `20 c8` |
| Erweiterte Geräte-ID (0x00F8, 4 Byte) | `20 C8 05 72` | getestet; Hardware-Revision `0x05`, Software-Index `0x72` |
| Regelungsfamilie | **VPlusHO1** – Vitotronic 200 (HO1) | openv-Wiki, Seite „Geräte" (ID `20C8`) |
| Beschreibung laut openv | Vitoplus 300 / Vitoladens 300 mit Vitotronic 200 (HO1); Öl-Brennwert-Wandgerät mit witterungsgeführter Regelung, Schaltuhr, 1 Heizkreis mit Mischer und 1 Heizkreis ohne Mischer | openv, **nicht** durch Typenschild bestätigt |
| Protokolle laut openv | 300 und KW | openv; hier wurde 300 erfolgreich genutzt |

Hinweis: Die Zuordnung der ID zur Regelungsfamilie stammt aus einer Community-Tabelle. Die genaue Anlagenbezeichnung (Kesselmodell, Leistung, Baujahr, Brennerfabrikat) steht auf dem Typenschild und lässt sich über Optolink nicht sicher ableiten.

## Noch nicht ermittelt

| Information | Status |
|---|---|
| Kesselmodell / Produktname | unbekannt – **Foto vom Typenschild** erbeten |
| Anzahl tatsächlich genutzter Heizkreise | unbekannt (laut Familie bis 2; Vorlauftemp. M2 liefert einen Wert, Heizkreis A1M1 nicht verifiziert) |
| Warmwasserbereitung | Speichertemperatur `0x0812` liefert plausible Werte → Speicher vorhanden (vermutet) |
| Brennertyp / Brennerstufen | unbekannt; laut Datenpunktliste nur „Betriebsstunden Stufe 1" → vermutlich einstufig, **nicht bestätigt** |
| Pumpen, weitere Fühler | unbekannt; Speicher-2- und Rücklauffühler liefern den Wert 20,0 °C (Platzhalter ohne Sensor, vermutet) |
| Unterstützte Betriebsmodi | nicht abgefragt |
| Firmware-Version | nur der Software-Index `0x72` bekannt |

Es wurden keine Eigenschaften anderer Heizungsmodelle übernommen.

## Anlagenschema

Adresse 0x7700 liefert 4. Das entspricht Heizkreis M2 plus Warmwasser, ohne ungemischten Heizkreis A1. Die Sensoren 5B und 17B sind nicht vorhanden. Das Typenschild wurde noch nicht abgeglichen.
