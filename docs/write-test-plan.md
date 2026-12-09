# Erster Schreibtest

Ziel: Nachweis, dass ein einzelner Schreibzugriff über das Gateway funktioniert, zurückgelesen wird und sich folgenlos rückgängig machen lässt. Es wird genau ein Datenpunkt getestet: `room_setpoint_normal_m2` (Adresse 0x3306, Raum-Solltemperatur normal, Heizkreis M2, Bereich 10 bis 30 °C). Kein Sicherheits- oder Codierparameter.

## Originalwerte vor dem Test (2026-12-09, per Optolink gelesen)

| Datenpunkt | Wert |
|---|---|
| room_setpoint_normal_m2 (Testobjekt) | 22 °C |
| room_setpoint_reduced_m2 | 3 °C |
| operating_mode_m2 | 2 (vermutet: Heizen und Warmwasser) |
| dhw_setpoint | 55 °C |
| heating_curve_slope_m2 | 1,2 |
| heating_curve_level_m2 | 3 K |

Diese Werte werden an der Anlage nicht verändert, außer dem Testobjekt, und dieses nur vorübergehend.

## Voraussetzungen

- Ausdrückliche Freigabe des Besitzers für genau diesen Test.
- Der Besitzer steht am Regler und sieht die Raum-Solltemperatur normal.
- Gateway läuft seit mindestens einigen Minuten ohne Fehler (`/api/v1/diagnostics`).

## Ablauf

1. In `config/config.yaml`: `writes.enabled: true` und `writes.test_release: [room_setpoint_normal_m2]`, Dienst neu starten. Im Dashboard unter Steuern ist dann nur dieser Wert entsperrt.
2. `scripts/write_test.py identity --approved`: schreibt 22 °C (den aktuellen Wert) und liest zurück. Es ändert sich nichts. Prüft Telegramm und Quittung.
3. `scripts/write_test.py change --to 23 --approved`: setzt 23 °C. Der Besitzer bestätigt am Display, dass dort 23 steht.
4. `scripts/write_test.py restore --approved`: setzt den gespeicherten Originalwert 22 °C zurück. Der Besitzer bestätigt am Display.
5. Config zurücksetzen (`writes.enabled: false`, `test_release: []`), Dienst neu starten.
6. Ergebnis steht automatisch in `docs/write-test-protocol.md`. Erst danach wird `write.verified: true` für diesen Datenpunkt im Profil gesetzt.

## Abbruch

Bei jedem Fehler (Zeitüberschreitung, abweichender Wert beim Zurücklesen, unerwartete Anzeige) wird nicht weiter geschrieben. Wiederherstellung: `restore`, oder den Wert direkt am Regler auf 22 °C stellen. Der Heizbetrieb bleibt in jedem Fall Sache des Reglers.

## Ergebnis (2026-12-09)

Der Test verlief wie geplant und ohne Auffälligkeiten.

| Schritt | Geschrieben | Zurückgelesen | Display |
|---|---|---|---|
| identity | 22 | 22 | 22 |
| change | 23 | 23 | 23 (erschien mit kurzer Verzögerung) |
| restore | 22 | 22 | 22 |

Damit ist das Schreibtelegramm (Funktion 0x02) samt Quittung an dieser Anlage bestätigt. `room_setpoint_normal_m2` steht seitdem im Profil auf `write.verified: true`. Das Gateway schreibt trotzdem nur, wenn `writes.enabled: true` in der Konfiguration steht; nach dem Test wurde es wieder auf `false` gesetzt.

Hinweis: Das Display übernimmt einen geschriebenen Wert mit einigen Sekunden Verzögerung. Die Rücklese-Prüfung des Gateways kommt unmittelbar und war trotzdem jedes Mal erfolgreich.

Nicht getestet und weiterhin gesperrt: Betriebsart, reduzierter Raum-Soll, Warmwasser-Soll, Heizkurve.

## Ergebnis zweiter Block (2026-12-09)

Gemeinsam getestet, ohne Sperre dazwischen, jeweils mit Identität, Änderung um einen Schritt und Rückstellung. Alle Schreibzugriffe wurden zurückgelesen und am Display bestätigt.

| Datenpunkt | Original | Test | Ergebnis |
|---|---|---|---|
| room_setpoint_reduced_m2 | 3 °C | 4 °C | bestätigt |
| dhw_setpoint | 55 °C | 56 °C | bestätigt |
| heating_curve_slope_m2 | 1,2 | 1,3 | bestätigt |
| heating_curve_level_m2 | 3 K | 4 K | bestätigt |
| operating_mode_m2 | 2 (Heizen und Warmwasser) | 1 (Nur Warmwasser) | bestätigt, danach zurück auf 2 |

Alle Originalwerte sind wiederhergestellt und am Display geprüft. Alle sechs Datenpunkte stehen im Profil auf `write.verified: true`. Die Betriebsart ist auf die getesteten Codes 1 und 2 begrenzt (`max: 2`); Code 0, 3 und 4 sind nicht getestet. Im Betrieb ist `writes.enabled: false`.

## Ergebnis Zeitprogramme Warmwasser (2026-12-09)

Vorher wurden alle Zeitprogramme gesichert (nicht im Repository). Jeweils Schreiben, Zurücklesen, Display-Prüfung, Rückstellung.

| Test | Geschrieben | Display | Ergebnis |
|---|---|---|---|
| Warmwasser Mittwoch | 02:40–08:00 (Original 02:30–08:00) | Mi zeigt 02:40–08:00, zweites Fenster leer | bestätigt; Rückstellung byte-identisch (`1340ffffffffffff`) |
| Warmwasser Sonntag, zwei Fenster | 02:30–08:00 und 17:00–18:00 (`13408890ffffffff`) | So zeigt beide Fenster; Mo–Fr und Sa unverändert 02:30–08:00 | bestätigt; zurückgestellt |

Damit ist die Wochentagsreihenfolge für Mittwoch (Index 2) und Sonntag (Index 6) belegt und das Schreiben von zwei Fenstern. Alle sieben Warmwasser-Zeitprogramme stehen im Profil auf `write.verified: true`. Zirkulation ist nur lesbar.

## Ergebnis Zeitprogramme Heizung M2 (2026-12-09)

| Test | Geschrieben | Display | Ergebnis |
|---|---|---|---|
| Heizung HK2 Mittwoch | 15:40–22:00 (Original 15:30–22:00) | Mi zeigt Fenster 1 15:40–22:00 Normal, Fenster 2 leer | bestätigt; zurückgestellt auf 15:30–22:00 |
| Heizung HK2 Sonntag, zwei Fenster | 06:00–08:00 und 15:30–22:00 (`30407bb0ffffffff`) | So zeigt beide Fenster, je Normal | bestätigt; zurückgestellt auf 15:30–22:00 |

Hinweis: Der Regler hatte die Zeit ursprünglich im zweiten Fenster (`ffff7bb0ffffffff`), vom Betreiber so eingestellt. Das Gateway schreibt Fenster immer lückenlos ab dem ersten Fenster. Auf Wunsch des Betreibers wurden danach auch Montag, Dienstag, Donnerstag, Freitag und Samstag so geschrieben. Alle sieben Tage liegen jetzt im ersten Fenster (`7bb0ffffffffffff`); die Zeiten und die Anzeige sind gleich. Heizung M2 und Warmwasser stehen im Profil auf `write.verified: true` (alle sieben Tage). Schreibzugriff im Betrieb: eingeschaltet.

## Ergebnis Betriebsart-Codes, Party und Sparbetrieb (2026-12-09)

**Betriebsart (`0x3323`)**, jeweils geschrieben, zurückgelesen und am Display geprüft:

| Code | Anzeige am Gerät | Freigabe |
|---|---|---|
| 0 | „Abschaltbetrieb“ (Menü Betriebsprogramm angehakt) | ja |
| 1 | „Nur Warmwasser“ | ja |
| 2 | „Heizen und Warmwasser“ | ja |
| 3 | „Externes Programm“, oben nur die Frostschutz-Schneeflocke | nein |
| 4 | „Externes Programm“, oben Warmwasser-, Heizungs- und Sonnensymbol | nein |

Messung (`docs/probe-run-6-external-modes.log`): In beiden externen Programmen steht die Heizkreispumpe still (kein Heizen). Code 4: Speicherladepumpe und Zirkulation laufen, Kessel-Soll 53 °C. Code 3: Speicherladepumpe läuft, Kessel-Soll fällt auf 19,7 °C (kein Aufheizen). Die Codes sind deshalb keine Komfortmodi („dauernd normal/reduziert“) und im Profil auf `max: 2` gesperrt. Bei der Rückkehr auf Code 2 stand die Anzeige wieder normal. Danach lud der Regler den Speicher einmal nach (Heizkreispumpe stand dabei ca. 20 Minuten still, Warmwasser-Vorrang); ob das mit dem Test zusammenhängt, ist nicht belegt.

**Party (`0x3303`), Sparbetrieb (`0x3302`), Party-Temperatur (`0x3308`)**
- Party und Sparbetrieb schließen sich gegenseitig aus (am Display und im Regler). Zustand: `0x3330` (Party), `0x3331` (Spar).
- Die Party-Temperatur liegt bei `0x3308` und ist nicht die normale Raumtemperatur (`0x3306`). Gefunden durch Vergleich der Adressen vor und nach dem Einstellen von 25 °C am Display (`docs/probe-run-7-party-baseline.log`, `docs/probe-run-8-party-25.log`).
- Über die API gesetzt und am Display bestätigt: Party an, Party-Temperatur 25 °C, Party aus, Sparbetrieb an und aus. Alle Werte danach auf den Ausgangszustand zurückgestellt (Party aus, 22 °C, Spar aus).
- Ein erster Party-Versuch (21:11) wurde vom Regler nicht übernommen (Rücklesen 0), der zweite (21:15) schon. Die Ursache ist nicht geklärt (möglicherweise war am Display ein Menü offen).
- Fehler im Ablauf: Eine zunächst falsch zugeordnete Adresse (`0x3306` als Party-Temperatur) änderte kurz die normale Raumtemperatur von 22 auf 23 °C. Sofort zurückgestellt und die Zuordnung korrigiert.
- Im Profil freigegeben: `party_m2`, `economy_m2`, `party_setpoint_m2`.

## Protokoll der Zustandswechsel

Neu: `data/state-changes.log` (klein, rotierend). Jeder Wechsel von Pumpen, Brenner, Störung und Einstellungen wird mit Zeitstempel protokolliert, zum Beispiel `heating_pump_m2: True -> False`. So lässt sich später nachvollziehen, wann die Heizkreispumpe oder die Speicherladung lief.

## Ferienprogramm (Abreise-/Rückreisetag)

Getestet am 2026-12-09. Gesetzt über `PUT /api/v1/holiday/m2` (Abreise 20.12.2026, Rückreise 22.12.2026), Rücklesen bestätigt. Display (Heizung, Ferienprogramm): Menüpunkt angehakt, Abreisetag 20.12.2026, Rückreisetag 22.12.2026, Optionen „Programm löschen“ und „Programm ändern“. Anschließend per API gelöscht (Rücklesen 1970-01-01 bestätigt, Reihenfolge Ende vor Start). Beide Datenpunkte sind freigegeben (`write.verified: true`).

## Lesewerte gegen das Display (Information, Allgemein), 2026-12-09 22:26

| Anzeige | Display | Gateway |
|---|---|---|
| Außentemperatur | 1 °C | 0,6 °C |
| Kesseltemperatur | 49 °C | 48,3 °C |
| Abgastemperatur | 50 °C | 50,5 °C |
| Brenner | Aus | aus |
| Betriebsstunden | 5807 h | 20 906 490 s = 5807,3 h |
| Uhrzeit | 22:26 | 22:26:20 |
| Datum | Mi 09.12.2026 | passt |

Die Werte stimmen im Rahmen der Rundung und des kleinen Zeitversatzes. Die Brennerstarts zeigt das Display an keiner Stelle (Information, Allgemein). Ein Vergleich ist deshalb nur indirekt möglich: Das Journal protokolliert jede Änderung des Zählers (`burner_starts: alt -> neu (+n)`) neben Brenner an/aus und der Laufzeit. Seit dem Start der Zählung heute: 11 Starts in 3796 s Brennerlaufzeit.

Fix: Beim Dienststart schrieb das Journal ein falsches „burner: an -> aus“; ein unbekannter Vorzustand wird nicht mehr protokolliert.

## Anzeigen laut Anleitung (Information)

Die Bedienungsanleitung führt unter Information, Allgemein weitere Abfragen auf (gemeinsame Vorlauftemperatur, Betriebsstunden je Brennerstufe, Brennstoffverbrauch, Sammelstörmeldung u. a.). Die Anzeige hängt von der Ausstattung ab. Am Display dieser Anlage erscheinen unter Allgemein nur Außentemperatur, Kesseltemperatur, Abgastemperatur, Brenner, Betriebsstunden, Uhrzeit und Datum. Es ist kein besonderer Modus nötig und nicht vorgesehen (die Fachkraft-Ebene bleibt unberührt). Folgen: Brennerstarts, Betriebsstunden je Stufe und Brennstoffverbrauch lassen sich am Display nicht gegenprüfen. Der Brenner ist modulierend (Technische Daten), die Stufenwerte sind vermutlich Modulationsdaten.
