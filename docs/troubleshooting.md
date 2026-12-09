# Fehlersuche

| Symptom | Ursache und Abhilfe |
|---|---|
| Dashboard: „Keine Verbindung zur Heizung“ | Kabel prüfen, `ls /dev/serial/by-id/`; das Gateway verbindet automatisch neu (Backoff 2 bis 60 s). `/api/v1/diagnostics` zeigt Fehler und Zähler. |
| `Permission denied` am Gerät | Benutzer nicht in `dialout`: `sudo usermod -aG dialout $USER`, neu anmelden. |
| `Device or resource busy` | Ein anderes Programm hält die Schnittstelle (z. B. ein Test-Skript oder ein zweiter Gateway-Prozess). `fuser /dev/ttyUSB0`. |
| Häufige Zeitüberschreitungen | Optikkopf sitzt nicht sauber, Kabel zu lang oder gestört. Intervalle in `polling.intervals` vergrößern. |
| „Gerät nicht unterstützt“ | Zur gelesenen Geräte-ID gibt es kein Profil in `profiles/`. Die ID steht in `/api/v1/device`. |
| Login-Dialog erscheint immer wieder | Token in `data/api_token` prüfen; im Browser Website-Daten für die Adresse löschen. |
| Schreiben liefert 403 | `writes.enabled` und `write.verified` prüfen, siehe [configuration.md](configuration.md). |
| Brennerstatus „wird ermittelt“ | Der Status wird aus dem Laufzeitzähler abgeleitet und braucht zwei Messungen. |

Die Heizung regelt unabhängig vom Gateway weiter. Wird das Gateway gestoppt oder fällt aus, ändert sich am Heizbetrieb nichts.
