# Konfiguration

Alle Optionen mit Standardwerten stehen in [`config/config.example.yaml`](../config/config.example.yaml). Die eigene Datei `config/config.yaml` wird nicht eingecheckt. Umgebungsvariablen: `VLH_CONFIG` (Pfad), `VLH_TRANSPORT` (`serial`/`mock`), `VLH_PORT` (HTTP-Port).

| Abschnitt | Zweck |
|---|---|
| `server` | Adresse und Port der API und des Dashboards |
| `discovery` | Ankündigung im lokalen Netz (mDNS), damit Home Assistant das Gateway findet (Standard: an) |
| `optolink` | Schnittstelle, Timeouts, Wiederholungen, Wiederverbindung |
| `device` | Verzeichnis der Geräteprofile; das Profil wird anhand der gelesenen Geräte-ID gewählt |
| `polling` | Abfrageintervalle je Gruppe, Veraltungsgrenze |
| `auth` | Token-Pflicht und Ort der Token-Datei |
| `writes` | Schreibfreigabe (Standard: aus), Mindestabstand, Audit-Datei |
| `consumption` | Öldurchsatz der Düse, Heizwert, Kalibrierfaktor, Zustandsdatei |
| `history` | Verlauf im Arbeitsspeicher für die Diagramme |

## Schreibzugriffe

Ein Schreibzugriff erfordert **alle** folgenden Bedingungen:

1. `writes.enabled: true` in der Konfiguration
2. `write.verified: true` für den Datenpunkt im Geräteprofil (erst nach einem dokumentierten Erstest)
3. Aktuelle, gültige Daten und bestehende Verbindung
4. Wert innerhalb von `min`/`max` und passend zu `step`
5. Zurücklesen nach dem Schreiben; weicht der Wert ab, wird ein Fehler gemeldet

Jeder Schreibversuch wird mit altem und neuem Wert in `data/audit.log` protokolliert. Sicherheits- und Codierparameter sind nicht als schreibbar definiert.

## Heizöl-Verbrauch

Ohne `consumption.oil_flow_l_per_h` werden nur Laufzeit und Starts gezählt, keine Liter. Der Durchsatz steht auf dem Düsenaufdruck oder im Inbetriebnahmeprotokoll. Das Ergebnis ist eine Berechnung aus der Brennerlaufzeit, keine Messung.

## Automatische Erkennung (mDNS)

Das Gateway meldet sich im lokalen Netz als Dienst `_viessmann-local._tcp.local.` an, mit Adresse, Port, Version und einer anonymen Kennung (ein Hash der Rechner-ID). Der Token und Heizungsdaten gehören nicht dazu. Home Assistant zeigt das Gateway danach unter „Entdeckt“ an, und du gibst nur noch den Token ein.

```yaml
discovery:
  enabled: true     # false schaltet die Ankündigung ab
  name: null        # Standard: "Viessmann Local <Rechnername>"
```

Im Demobetrieb (`optolink.transport: mock`) und bei `server.host: 127.0.0.1` wird nichts angekündigt. Schlägt die Ankündigung fehl (zum Beispiel ohne Multicast im Netz), läuft das Gateway normal weiter, und die Integration lässt sich von Hand mit Adresse und Token einrichten. Mit eingeschaltetem Docker- oder VLAN-Netz muss Multicast zwischen Home Assistant und dem Pi durchgelassen werden.
