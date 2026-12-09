# Protokoll Schreibtests

Jeder Eintrag ist ein einzelner Schreibzugriff über das Gateway, mit Rücklesen.

## 2026-12-09T20:25:12  room_setpoint_normal_m2  Schritt: identity
- Zielwert: 22
- HTTP: 200
- vorher: 22, zurückgelesen: 22, bestätigt: True


## 2026-12-09T20:25:40  room_setpoint_normal_m2  Schritt: change
- Zielwert: 23.0
- HTTP: 200
- vorher: 22, zurückgelesen: 23, bestätigt: True


## 2026-12-09T20:26:37  room_setpoint_normal_m2  Schritt: restore
- Zielwert: 22
- HTTP: 200
- vorher: 23, zurückgelesen: 22, bestätigt: True

