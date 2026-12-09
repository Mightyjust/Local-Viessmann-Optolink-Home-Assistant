# Ölverbrauch: Kalibrierung mit dem Tankstand

Das Dashboard rechnet den Verbrauch aus der Brennerlaufzeit mal Öldurchsatz (`consumption.oil_flow_l_per_h`, vorläufig 1,5 l/h). Der Brenner (Vitoladens 300-W J3HA) moduliert zwischen etwa 1,0 und 1,9 bzw. 2,3 l/h, der echte Durchschnitt ist unbekannt. Der Tankstand ist die Gegenprobe.

## Messpunkte

| Datum und Zeit | Brennerlaufzeit-Zähler | Tankanzeige | Bemerkung |
|---|---|---|---|
| 2026-12-09 22:57 | 20 906 490 s (5807,3 h) | ca. 350 Liter (Schätzung, plus/minus 50) | Zwei Schütz-Anzeigen „TIT-K Std., L'Integrale 1500 L“, beide Zeiger zwischen den Strichen 300 und 400 |

Die Anzeige ist ein Zeigerinstrument mit Strichen im 100-Liter-Abstand. Die Ablesung ist grob. Für einen brauchbaren Wert sollten zwischen zwei Messungen mindestens 100 bis 150 Liter Verbrauch liegen (im Winter etwa zwei bis vier Wochen).

## Ablauf

1. Anzeige gerade von vorn fotografieren oder auf 25 Liter genau ablesen, Datum und Uhrzeit notieren.
2. Aus dem Gateway die Brennerlaufzeit zwischen den beiden Zeitpunkten nehmen (Zähler `burner_runtime_s`).
3. Echter Durchsatz = verbrauchte Liter geteilt durch Brennerstunden. Daraus `oil_flow_l_per_h` bzw. `calibration_factor` setzen.
4. Nach einer Öllieferung beginnt die Messreihe neu (Tankstand vor und nach der Lieferung notieren).

Zu beachten: Bei mehreren verbundenen Tanks (Batterie) zeigen alle Anzeigen denselben Füllstand, der Verbrauch ergibt sich aus der Summe aller Tanks.
