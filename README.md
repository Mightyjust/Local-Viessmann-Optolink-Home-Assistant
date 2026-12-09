# Viessmann Local Heating Assistant

Lokales Gateway zwischen einer Viessmann-Ölheizung (Optolink) und Home Assistant – ohne Cloud, ohne Viessmann-Konto, ohne MQTT.

Status: **Version 0.2.0.** Gateway mit REST-API, WebSocket, Token-Authentifizierung und Browser-Dashboard läuft an einer echten Vitotronic 200 HO1 (Vitoladens 300-W). Gelesen wird standardmäßig nur. Schreiben ist ausgeschaltet, bis du es in der Konfiguration einschaltest, und gilt nur für Werte, deren Schreiben am Display der Heizung bestätigt wurde (Sollwerte, Betriebsart, Party und Sparbetrieb, Zeitprogramme, Ferienprogramm). Sicherheits- und Codierwerte sind nie schreibbar. Die Home-Assistant-Integration (HACS) liegt in einem eigenen Repository.

## Funktionen

- Eigenes, schlankes Optolink-Protokoll (300/VS2), serielle Anfragen über eine Warteschlange, Zeitüberschreitungen, Wiederholungen, automatische Wiederverbindung, Statistik
- Geräteprofile in YAML, die Zuordnung erfolgt über die gelesene Geräte-ID (aktuell `0x20C8`)
- Cache mit Zeitstempel, Gültigkeit und Veraltungsmarkierung; Brennerstatus und Heizölverbrauch werden aus der Laufzeit berechnet
- REST-API und WebSocket ([docs/api.md](docs/api.md))
- Dashboard unter `http://<pi>:8080/` für Handy und Desktop: Anlagenschema, Verlauf, Verbrauch, Zeitprogramme, Steuerung (gesperrt, solange Schreiben nicht freigegeben ist), Prüfstand und Systemstatus. Keine externen Dienste, funktioniert ohne Internet.
- Die Heizung bleibt eigenständig: das Gateway greift nur lesend zu, außer bei ausdrücklicher Freigabe. Geschrieben wird nur mit Plausibilitätsprüfung, Rücklesen und Protokoll.
- Automatische Erkennung im Netz (mDNS), damit Home Assistant das Gateway findet.

## Ergebnisse der Analyse

- Optolink-USB-Kabel: CH340 (`1a86:7523`), stabiler Pfad `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`
- Protokoll: 300 (VS2), 4800 Baud 8E2
- Geräte-ID `0x20C8` (Vitotronic 200 HO1, Familie VPlusHO1 laut openv), Anlagenschema 4: Heizkreis M2 mit Warmwasser

## Dokumentation

| Dokument | Inhalt |
|---|---|
| [docs/report-phase1-3.md](docs/report-phase1-3.md) | Ergebnisbericht |
| [docs/system-analysis.md](docs/system-analysis.md) | Raspberry Pi, USB, Gerätepfad |
| [docs/device-identification.md](docs/device-identification.md) | Geräteidentifikation |
| [docs/datapoints.md](docs/datapoints.md) | Datenpunktkatalog |
| [docs/architecture.md](docs/architecture.md) | Architekturvergleich und Empfehlung |
| [docs/installation.md](docs/installation.md) | Installation, Dienst, Dashboard |
| [docs/configuration.md](docs/configuration.md) | Konfiguration, Schreibfreigabe |
| [docs/api.md](docs/api.md) | REST und WebSocket |
| [docs/troubleshooting.md](docs/troubleshooting.md) | Fehlersuche |
| [docs/roadmap.md](docs/roadmap.md) | Roadmap |
| [docs/changelog.md](docs/changelog.md) | Änderungen |

## Home Assistant

Die Integration wird über HACS aus dem eigenen Repository [Local-Viessmann-Home-Assistant-Integration](https://github.com/Mightyjust/Local-Viessmann-Home-Assistant-Integration) installiert (HACS, Benutzerdefinierte Repositories, Kategorie „Integration“). **Dieses Repository ist nicht für HACS gedacht**, das Gateway läuft auf dem Raspberry Pi und wird per `git clone` installiert. Der Ordner `custom_components/` hier ist die Quelle der Integration, aus der das andere Repository entsteht. Details in [docs/home-assistant.md](docs/home-assistant.md).

## Schnellstart

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp config/config.example.yaml config/config.yaml
.venv/bin/python -m app.main
```

Ohne Heizung zum Ausprobieren: `VLH_TRANSPORT=mock`. Details in [docs/installation.md](docs/installation.md).

`scripts/optolink_read_probe.py` ist das eigenständige Lese-Werkzeug aus Phase 3 und enthält keine Schreibfunktion.

## Quellen und Lizenzen

- [openv-Wiki](https://github.com/openv/openv/wiki) – Geräte-IDs, Adressen, Protokoll
- [optolink-splitter](https://github.com/philippoo66/optolink-splitter) (GPL-3.0) – nur Referenz, kein Code übernommen
- [vcontrold](https://github.com/openv/vcontrold) – Referenz
- Viessmann-Datenpunktlisten (ViessData21) – Adressen und Typen für 0x20C8
- Schrift Archivo (SIL OFL 1.1), Lizenztext in `app/web/static/fonts/`

Die Nutzung erfolgt auf eigene Verantwortung. Die originale Viessmann-Regelung bleibt für Heizungsregelung und Sicherheitsfunktionen zuständig.

## Lizenz

GNU General Public License, Version 3 (GPL-3.0), siehe `LICENSE`. Copyright (C) 2026 Mighty. Die Verbindung zur Heizung nutzt Protokollwissen aus dem openv-Projekt; die Optolink-Referenzimplementierung von philippoo66 steht ebenfalls unter GPL-3.0. Eigener Code wurde nicht daraus kopiert.
