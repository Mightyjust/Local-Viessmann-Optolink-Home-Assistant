# REST- und WebSocket-API (v1)

Interaktive Dokumentation: `http://<pi>:8080/api/docs`.

## Authentifizierung

Alle Endpunkte außer `/api/v1/health` verlangen den Token als `Authorization: Bearer <token>` oder `X-API-Token: <token>`. Falsche Tokens werden mit 401 und kurzer Verzögerung beantwortet. Der Token wird nie geloggt.

## Endpunkte

| Methode | Pfad | Inhalt |
|---|---|---|
| GET | `/api/v1/health` | Lebenszeichen, ohne Daten (`auth_required`) |
| GET | `/api/v1/status` | Phase, Gerät, Verbindung, Brenner, Störung |
| GET | `/api/v1/device` | Geräte-ID, Modell, Familie, Protokoll, Anlagenschema |
| GET | `/api/v1/capabilities` | Unterstützte Funktionen, schreibbare Datenpunkte |
| GET | `/api/v1/datapoints` | Katalog mit Prüfstatus |
| GET | `/api/v1/values` | Alle Werte aus dem Cache |
| GET | `/api/v1/temperatures` | Temperaturen |
| GET | `/api/v1/burner` | Brennerstatus (abgeleitet), Laufzeit, Starts |
| GET | `/api/v1/heating-circuits` | Heizkreise |
| GET | `/api/v1/hot-water` | Warmwasser |
| GET | `/api/v1/consumption` | Berechneter Verbrauch (heute, 7 Tage, 30 Tage, gesamt) |
| GET | `/api/v1/schedules` | Zeitprogramme (Heizung M2, Warmwasser, Zirkulation), nur lesend |
| PUT | `/api/v1/schedules/{programm}/{tag}` | Einen Tag eines Zeitprogramms ersetzen, Body `{"slots":[{"on":"02:30","off":"08:00"}]}`; programm `hot_water` (freigegeben), tag `mo` bis `so`; nur mit aktivem Schreibzugriff |
| GET | `/api/v1/holiday` | Ferienprogramm (Datum, gesetzt oder nicht) |
| PUT | `/api/v1/holiday/{kreis}` | Ferienprogramm setzen (`start`, `end`) oder löschen (`clear: true`); nur mit aktivem Schreibzugriff und freigegeben |
| GET | `/api/v1/faults` | Störungen |
| GET | `/api/v1/diagnostics` | Kommunikationsstatistik |
| GET | `/api/v1/history?names=a,b&hours=6` | Verlauf der letzten Stunden (Arbeitsspeicher) |
| POST | `/api/v1/token` | Token ersetzen (`{"new_token": "..."}` oder leer für einen zufälligen); alle WebSocket-Sitzungen werden mit 4401 beendet |
| PATCH | `/api/v1/heating-circuits/{id}` | Schreiben, nur bei Freigabe |
| PATCH | `/api/v1/hot-water` | Schreiben, nur bei Freigabe |

Jeder Wert enthält `value`, `unit`, `timestamp`, `age_s`, `available`, `valid`, `stale`, `error` und `status` (Prüfstatus des Datenpunkts). Ein veralteter Wert wird nicht versteckt, sondern mit `stale: true` markiert.

Fehlercodes beim Schreiben: 403 nicht freigegeben, 404 unbekannter Heizkreis, 422 ungültiger Wert, 502 Gerätefehler oder Abweichung beim Zurücklesen, 503 keine Verbindung, 504 Zeitüberschreitung.

## WebSocket `/api/v1/ws`

1. Verbinden, dann als erste Nachricht `{"type":"auth","token":"..."}` senden.
2. Antwort: `{"type":"snapshot", ...}` mit allen Werten.
3. Danach Ereignisse: `value_changed`, `burner_started`, `burner_stopped`, `fault_detected`, `fault_cleared`, `connection_lost`, `connection_restored`, `resync`. Alle 25 s kommt ein `ping`.

Schließcodes: 4401 Token ungültig, 4429 zu viele Clients (maximal 10). Bei `resync` die Daten neu per REST laden.
