# Installation auf dem Raspberry Pi

Getestet auf Raspberry Pi 5, Debian 13, Python 3.13. Es werden keine Root-Rechte für die Anwendung benötigt.

## Voraussetzungen

- Optolink-USB-Kabel (CH340). Der Benutzer muss in der Gruppe `dialout` sein (`id`).
- Python 3.11 oder neuer mit `venv`.

## Einrichten

```bash
git clone https://github.com/Mightyjust/Local-Viessmann-Optolink-Home-Assistant.git viessmann-local
cd viessmann-local
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp config/config.example.yaml config/config.yaml
```

In `config/config.yaml` bei `optolink.port` den eigenen Gerätepfad eintragen (`ls /dev/serial/by-id/`).

## Demo ohne Heizung

```bash
VLH_TRANSPORT=mock VLH_PORT=8081 .venv/bin/python -m app.main
```

Das Dashboard öffnet sich unter `http://<pi>:8081/` und zeigt simulierte Werte.

## Als Dienst betreiben (ohne sudo)

```bash
mkdir -p ~/.config/systemd/user
cp systemd/viessmann-local.user.service ~/.config/systemd/user/viessmann-local.service
systemctl --user daemon-reload
systemctl --user enable --now viessmann-local
loginctl enable-linger "$USER"      # Start auch ohne Anmeldung, nach dem Booten
```

Mit Root-Rechten kann stattdessen `systemd/viessmann-local.service` nach `/etc/systemd/system/` kopiert werden (mit Härtung).

Logs: `journalctl --user -u viessmann-local -f`

## Token und Dashboard

Beim ersten Start entsteht `data/api_token` (Rechte 600). Ausgeben mit `cat data/api_token`.

Das Dashboard liegt unter `http://<pi>:8080/`. Auf dem Handy kann der Token einmalig über `http://<pi>:8080/#token=<TOKEN>` übernommen werden. Er wird dann im Browser gespeichert und aus der Adresszeile entfernt.

Ändern lässt sich der Token im Dashboard unter System, Token ändern (16 bis 128 sichtbare Zeichen oder leer für einen zufälligen). Danach müssen sich alle anderen Geräte neu anmelden.

Das Gateway gehört nur ins lokale Netz. Es gibt kein TLS; nicht ins Internet weiterleiten.

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Die Tests laufen ausschließlich gegen einen simulierten Gerätestand und schreiben nie auf die Heizung.
