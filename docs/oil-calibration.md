# Ölverbrauch: Kalibrierung mit dem Tankstand

Das Dashboard rechnet den Verbrauch aus der Brennerlaufzeit mal Öldurchsatz (`consumption.oil_flow_l_per_h`, vorläufig 1,5 l/h). Der Brenner (Vitoladens 300-W J3HA) moduliert zwischen etwa 1,0 und 1,9 bzw. 2,3 l/h, der echte Durchschnitt ist unbekannt. Der Tankstand ist die Gegenprobe.

## Messpunkte

| Datum und Zeit | Brennerlaufzeit-Zähler | Tankanzeige | Bemerkung |
|---|---|---|---|
| 2026-12-09 22:57 | 20 906 490 s (5807,3 h) | ca. 360 Liter je Anzeige (Nahaufnahme, plus/minus 30) | Schütz „TIT-K Std., L'Integrale 1500 L“, Zeiger zwischen den Strichen 300 und 400, näher an 400. Die Tanks sind verbunden, alle Anzeigen zeigen denselben Stand. |

Die Anzeige ist ein Zeigerinstrument mit Strichen im 100-Liter-Abstand. Die Ablesung ist grob. Für einen brauchbaren Wert sollten zwischen zwei Messungen mindestens 100 bis 150 Liter Verbrauch liegen (im Winter etwa zwei bis vier Wochen).

## Ablauf

1. Anzeige gerade von vorn fotografieren oder auf 25 Liter genau ablesen, Datum und Uhrzeit notieren.
2. Aus dem Gateway die Brennerlaufzeit zwischen den beiden Zeitpunkten nehmen (Zähler `burner_runtime_s`).
3. Echter Durchsatz = verbrauchte Liter geteilt durch Brennerstunden. Daraus `oil_flow_l_per_h` bzw. `calibration_factor` setzen.
4. Nach einer Öllieferung beginnt die Messreihe neu (Tankstand vor und nach der Lieferung notieren).

Zu beachten: Die Tanks sind verbunden (Batterie). Alle Anzeigen zeigen denselben Füllstand, jede Anzeige ist auf einen Tank mit 1500 Litern skaliert. Der Gesamtverbrauch ist der Abfall der Anzeige mal Anzahl der verbundenen Tanks (bei gleich großen Tanks). Hier: zwei gleiche Tanks mit je 1500 Litern, also etwa 720 Liter Gesamtinhalt beim Startwert (2 x 360).
