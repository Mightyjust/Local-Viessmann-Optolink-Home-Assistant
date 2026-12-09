# Home-Assistant-Integration

Die Integration `viessmann_local` liegt in `custom_components/viessmann_local/`. Sie spricht nur mit dem lokalen Gateway (REST), nicht mit der Heizung und nicht mit einer Cloud. Sie braucht keine zusätzlichen Python-Pakete.

## Installation

**Von Hand:** Den Ordner `custom_components/viessmann_local` in das Konfigurationsverzeichnis von Home Assistant kopieren (neben `configuration.yaml`) und Home Assistant neu starten.

**Über HACS:** Dieses Repository als benutzerdefiniertes Repository (Kategorie Integration) hinzufügen.

**Automatisch:** Läuft das Gateway im selben Netz (mit Version 0.2.0 oder neuer), erscheint es in Home Assistant unter Einstellungen, Geräte und Dienste als „Entdeckt“. Du gibst nur den API-Token ein. Ändert sich später die IP-Adresse des Raspberry Pi, findet Home Assistant das Gateway wieder und aktualisiert die Adresse selbst.

**Von Hand:** Einstellungen, Geräte und Dienste, Integration hinzufügen, „Viessmann Local Heating Integration“. Einzugeben sind Adresse und Port des Gateways (Standard 8080) und der API-Token aus `data/api_token` (oder der im Dashboard gesetzte Token).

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
| Zahlen und Auswahl (Soll, Betriebsart, Party-Temperatur) | **Nur**, wenn im Gateway `writes.enabled: true` gilt und der Datenpunkt im Profil geprüft ist. Sonst gibt es sie nicht. |
| Schalter Partybetrieb, Sparbetrieb | Gleiche Bedingung. Party und Sparbetrieb schließen sich in der Regelung gegenseitig aus. |
| Sensor „Zeitprogramm Heizung M2“ und „Zeitprogramm Warmwasser“ | Zustand: die Schaltzeiten von heute. Attribute: alle sieben Tage (`mo` bis `so`), `writable`. |
| Binärsensor „Ferienprogramm“ | An, solange das Ferienprogramm läuft (Abreisetag bis Rückreisetag). Attribute `set`, `start_date`, `end_date`. |

Ein Wert, der veraltet oder ungültig ist (zum Beispiel bei unterbrochener Verbindung zur Heizung), erscheint als „nicht verfügbar“, nie als alter Wert. Das Gateway wird alle 15 Sekunden aus seinem Cache abgefragt; das belastet die Heizung nicht zusätzlich.

## Dienste

Alle drei Dienste schreiben nur, wenn das Gateway Schreiben freigegeben hat. Das Gateway prüft die Eingabe, schreibt und liest zurück. Bei einer Ablehnung zeigt Home Assistant die Meldung der Heizung an.

| Dienst | Ziel | Felder |
|---|---|---|
| `viessmann_local.set_schedule` | Sensor „Zeitprogramm …“ | `days` (`mo`, `di`, `mi`, `do`, `fr`, `sa`, `so`), `slots` (bis 4 Fenster mit `on` und `off`, 10-Minuten-Raster, 00:00 bis 24:00, aufsteigend, ohne Überlappung). Eine leere Liste schaltet den Tag aus. |
| `viessmann_local.set_holiday` | Binärsensor „Ferienprogramm“ | `start_date` (Abreisetag), `end_date` (Rückreisetag, nicht in der Vergangenheit, höchstens 366 Tage) |
| `viessmann_local.clear_holiday` | Binärsensor „Ferienprogramm“ | keine |

Beispiel (Heizung werktags früh und abends):

```yaml
service: viessmann_local.set_schedule
target:
  entity_id: sensor.heizung_zeitprogramm_heizung_m2
data:
  days: [mo, di, mi, do, fr]
  slots:
    - {on: "06:00", off: "08:00"}
    - {on: "17:00", off: "22:00"}
```

### Thermostat und Warmwasser

| Entität | Was sie zeigt und ändert |
|---|---|
| `climate.heizung_heizkreis_m2` | **Heizen** und **Aus** (Aus ist die Betriebsart „Nur Warmwasser“: Heizung aus, Warmwasser und Frostschutz laufen weiter). Solltemperatur normal (10 bis 30 °C). Voreinstellungen: Keine, **Eco** (Sparbetrieb) und **Party**. Während Party zeigt und ändert die Solltemperatur die Party-Raumtemperatur. Die Aktion „Heizen“ oder „Leerlauf“ folgt der Heizkreispumpe. |
| `water_heater.heizung_warmwasser` | Ist- und Solltemperatur (30 bis 60 °C). Der Zustand zeigt „heating“ (Ladepumpe läuft), „idle“ oder „off“. |

Die Regelung bleibt bei der Viessmann-Steuerung: Die Entitäten verändern nur Sollwerte und Betriebsarten, genau wie das Display. Das Warmwasser hat bewusst keinen Ein/Aus-Schalter, denn „Aus“ wäre auf dieser Anlage die Betriebsart des ganzen Heizkreises („Abschaltbetrieb“). Die Entitäten ändern nur, wenn am Gateway Schreiben eingeschaltet und der Wert freigegeben ist. Sonst sind sie nur lesend.

## Grenzen dieser Version

- Getestet ist die Integration mit automatischen Tests (Home-Assistant-Testumgebung gegen ein simuliertes Gateway). Die Schreibzugriffe selbst sind am Display der echten Heizung geprüft. Ein Zirkulationsprogramm gibt es nicht: Die unterstützte Anlage hat keine Zirkulationspumpe.
- Das Thermostat hat keine Ist-Raumtemperatur, weil die Anlage keinen Raumfühler hat.

## Tests der Integration

Die Tests für die Integration liegen in `tests_integration/` und brauchen eine eigene Umgebung (die Home-Assistant-Testbibliothek ist groß und gehört nicht zum Gateway):

```bash
python3 -m venv .venv-ha
.venv-ha/bin/pip install pytest-homeassistant-custom-component
.venv-ha/bin/python -m pytest tests_integration
```

Sie laufen gegen ein simuliertes Gateway und prüfen unter anderem, dass Party und Sparbetrieb Schalter sind, dass `set_schedule` die Tage der Reihe nach schreibt und bei einer Ablehnung meldet, wie weit er gekommen ist, und wann das Ferienprogramm als aktiv gilt.
