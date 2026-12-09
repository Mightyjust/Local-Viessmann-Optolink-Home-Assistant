# Viessmann Local Heating Assistant

Lokales Gateway zwischen einer Viessmann-Ölheizung (Optolink) und Home Assistant – ohne Cloud, ohne Viessmann-Konto, ohne MQTT.

Status: **Phase 1–3 (lesend) abgeschlossen**, Gateway-Anwendung noch nicht begonnen. Es erfolgen keine Schreibzugriffe auf die Heizung.

## Ergebnisse bisher

- Optolink-USB-Kabel: CH340 (`1a86:7523`), stabiler Pfad `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`
- Protokoll: 300 (VS2), 4800 Baud 8E2
- Geräte-ID `0x20C8` (Vitotronic 200 HO1, Familie VPlusHO1 laut openv)

## Dokumentation

| Dokument | Inhalt |
|---|---|
| [docs/report-phase1-3.md](docs/report-phase1-3.md) | Ergebnisbericht |
| [docs/system-analysis.md](docs/system-analysis.md) | Raspberry Pi, USB, Gerätepfad |
| [docs/device-identification.md](docs/device-identification.md) | Geräteidentifikation |
| [docs/datapoints.md](docs/datapoints.md) | Datenpunktkatalog |
| [docs/architecture.md](docs/architecture.md) | Architekturvergleich und Empfehlung |
| [docs/roadmap.md](docs/roadmap.md) | Roadmap |
| [docs/changelog.md](docs/changelog.md) | Änderungen |

## Lesenden Test ausführen

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/optolink_read_probe.py --protocol 300 --read 0x0810:2
```

`scripts/optolink_read_probe.py` enthält ausschließlich Lese-Telegramme; Schreibfunktionen existieren dort nicht.

## Quellen und Lizenzen

- [openv-Wiki](https://github.com/openv/openv/wiki) – Geräte-IDs, Adressen, Protokoll
- [optolink-splitter](https://github.com/philippoo66/optolink-splitter) (GPL-3.0) – nur Referenz, kein Code übernommen
- [vcontrold](https://github.com/openv/vcontrold) – Referenz

Die Nutzung erfolgt auf eigene Verantwortung. Die originale Viessmann-Regelung bleibt für Heizungsregelung und Sicherheitsfunktionen zuständig.
