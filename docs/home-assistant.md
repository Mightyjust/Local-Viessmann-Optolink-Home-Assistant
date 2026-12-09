# Home-Assistant-Integration

Die Integration `viessmann_local` liegt in `custom_components/viessmann_local/`. Sie spricht nur mit dem lokalen Gateway (REST), nicht mit der Heizung und nicht mit einer Cloud. Sie braucht keine zusätzlichen Python-Pakete.

## Installation

**Von Hand:** Den Ordner `custom_components/viessmann_local` in das Konfigurationsverzeichnis von Home Assistant kopieren (neben `configuration.yaml`) und Home Assistant neu starten.

**Über HACS:** Dieses Repository als benutzerdefiniertes Repository (Kategorie Integration) hinzufügen.

Danach: Einstellungen, Geräte und Dienste, Integration hinzufügen, „Viessmann Local Heating Assistant“. Einzugeben sind Adresse und Port des Gateways (Standard 8080) und der API-Token aus `data/api_token` (oder der im Dashboard gesetzte Token).

Wird der Token im Dashboard geändert, fragt Home Assistant nach dem neuen Token (Neu-Authentifizierung).

## Entitäten

| Entität | Hinweis |
|---|---|
| Sensoren Außen-, Kessel-, Vorlauf-, Warmwasser-, Abgastemperatur | Messwerte, Klasse Temperatur |
| Brennerlaufzeit | Stunden, aus dem Zähler der Regelung |
| Binärsensoren Brenner, Pumpen, Störung | Brenner wird aus der Laufzeit abgeleitet (Attribut `derived`) |
| Verbindung zur Heizung | Diagnose: ob das Gateway die Regelung erreicht |
| Heizöl und Energieinhalt (berechnet) | Nur, wenn im Gateway ein Öldurchsatz konfiguriert ist. Berechnung, keine Messung. Für das Energie-Dashboard geeignet. |
| Brennerstarts | Standardmäßig deaktiviert, die Bedeutung des Zählers ist noch nicht am Display bestätigt |
| Sollwerte, Betriebsart, Heizkurve | Diagnose-Sensoren (teils standardmäßig deaktiviert) |
| Zahlen und Auswahl (Soll, Betriebsart) | **Nur**, wenn im Gateway `writes.enabled: true` gilt und der Datenpunkt im Profil geprüft ist. Sonst gibt es sie nicht. |

Ein Wert, der veraltet oder ungültig ist (zum Beispiel bei unterbrochener Verbindung zur Heizung), erscheint als „nicht verfügbar“, nie als alter Wert. Das Gateway wird alle 15 Sekunden aus seinem Cache abgefragt; das belastet die Heizung nicht zusätzlich.

## Grenzen dieser Version

- Keine `climate`- und `water_heater`-Entitäten. Sie kommen, sobald das Schreiben an der echten Heizung getestet ist.
- Getestet ist die Integration bisher nur gegen eine simulierte Antwort des Gateways, noch nicht in einer echten Home-Assistant-Instanz (siehe Changelog).
