# Systemanalyse (Phase 1)

Stand: 2026-12-09. Alle Ergebnisse stammen aus rein lesenden Diagnosebefehlen.

## Raspberry Pi

| Eigenschaft | Wert |
|---|---|
| Modell | Raspberry Pi 5 Model B Rev 1.0 |
| Architektur | aarch64 |
| Arbeitsspeicher | 7,9 GiB (Swap 2,0 GiB) |
| Betriebssystem | Debian GNU/Linux 13 (trixie), Raspberry Pi OS |
| Kernel | 6.18.65+rpt-rpi-2712 (PREEMPT) |
| Python | 3.13.5 (`venv`/`ensurepip` vorhanden) |
| Speicher | 29 GB SD-Karte, 9 % belegt |
| Netzwerk | WLAN (`wlan0`) aktiv, `eth0` ohne Verbindung (IP-Adresse bewusst nicht dokumentiert) |
| Laufende Dienste | ssh, NetworkManager, wpa_supplicant, avahi-daemon, bluetooth, cron, systemd-timesyncd, udisks2, polkit |

Hinweis: Das Zielsystem der späteren Anwendung sind auch ältere Raspberry-Pi-Modelle (Pi 3 / Pi 4 mit 1 GB). Die Entwicklungsplattform ist deutlich leistungsstärker; Ressourcenmessungen erfolgen später und werden separat dokumentiert.

## Optolink-USB-Kabel

| Eigenschaft | Wert |
|---|---|
| USB-ID | `1a86:7523` |
| Hersteller laut USB-Datenbank | QinHeng Electronics, „CH340 serial converter" |
| Produktstring | „USB Serial" (keine Seriennummer, kein Herstellerstring) |
| Kernel-Treiber | `ch341` / `usbserial` (im Kernel enthalten, nichts nachzuinstallieren) |
| Gerätedatei | `/dev/ttyUSB0` (`crw-rw---- root:dialout`) |
| Stabiler Pfad | `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0` |
| Alternativer stabiler Pfad | `/dev/serial/by-path/platform-xhci-hcd.1-usb-0:1:1.0-port0` (an USB-Port gebunden) |
| Benutzerrechte | Benutzer `raspberry` ist Mitglied der Gruppe `dialout` – Zugriff ohne weitere Rechte |
| Blockierende Prozesse | keine (`fuser /dev/ttyUSB0` leer, kein getty auf dem Port) |

Kernel-Log (Auszug):

```text
ch341 3-1:1.0: ch341-uart converter detected
usb 3-1: ch341-uart converter now attached to ttyUSB0
```

### Bewertung des Gerätepfads

- Die Software soll `/dev/serial/by-id/...` verwenden (konfigurierbar), niemals `ttyUSB0` fest.
- Da das Kabel keine Seriennummer meldet, ist der by-id-Name nicht eindeutig, sobald ein zweiter CH340-Adapter angeschlossen wird. Für den aktuellen Aufbau (ein Adapter) ist das unkritisch. Sollte später ein zweiter gleichartiger Adapter hinzukommen, bietet sich eine udev-Regel auf Basis des USB-Ports (`ID_PATH`) mit einem eigenen Symlink an.
- Es waren keine udev-Regeln und keine Änderungen an Berechtigungen nötig. Kein `chmod 777`.

## Durchgeführte Systemänderungen

Keine Änderung an der Systemkonfiguration. Im Home-Verzeichnis wurden angelegt:

- `~/viessmann-local/` – Projektverzeichnis mit Python-venv (`.venv`) und `pyserial` 3.5 (nur im venv)
- `~/optolink-ref/` – heruntergeladene Referenzquellen des Optolink-Splitters (nicht Teil dieses Repositories)

Nicht installiert: `git` (fehlt, Installation benötigt `sudo`).
