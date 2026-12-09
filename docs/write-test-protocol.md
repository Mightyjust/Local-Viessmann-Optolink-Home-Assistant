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


## 2026-12-09T20:29:49  room_setpoint_reduced_m2  Schritt: identity
- Zielwert: 3
- HTTP: 200
- vorher: 3, zurückgelesen: 3, bestätigt: True


## 2026-12-09T20:29:51  dhw_setpoint  Schritt: identity
- Zielwert: 55
- HTTP: 200
- vorher: 55, zurückgelesen: 55, bestätigt: True


## 2026-12-09T20:29:53  heating_curve_slope_m2  Schritt: identity
- Zielwert: 1.2
- HTTP: 200
- vorher: 1.2, zurückgelesen: 1.2, bestätigt: True


## 2026-12-09T20:29:55  heating_curve_level_m2  Schritt: identity
- Zielwert: 3
- HTTP: 200
- vorher: 3, zurückgelesen: 3, bestätigt: True


## 2026-12-09T20:30:03  room_setpoint_reduced_m2  Schritt: change
- Zielwert: 4.0
- HTTP: 200
- vorher: 3, zurückgelesen: 4, bestätigt: True


## 2026-12-09T20:30:05  dhw_setpoint  Schritt: change
- Zielwert: 56.0
- HTTP: 200
- vorher: 55, zurückgelesen: 56, bestätigt: True


## 2026-12-09T20:30:07  heating_curve_slope_m2  Schritt: change
- Zielwert: 1.3
- HTTP: 200
- vorher: 1.2, zurückgelesen: 1.3, bestätigt: True


## 2026-12-09T20:30:09  heating_curve_level_m2  Schritt: change
- Zielwert: 4.0
- HTTP: 200
- vorher: 3, zurückgelesen: 4, bestätigt: True


## 2026-12-09T20:31:07  room_setpoint_reduced_m2  Schritt: restore
- Zielwert: 3
- HTTP: 200
- vorher: 4, zurückgelesen: 3, bestätigt: True


## 2026-12-09T20:31:09  dhw_setpoint  Schritt: restore
- Zielwert: 55
- HTTP: 200
- vorher: 56, zurückgelesen: 55, bestätigt: True


## 2026-12-09T20:31:11  heating_curve_slope_m2  Schritt: restore
- Zielwert: 1.2
- HTTP: 200
- vorher: 1.3, zurückgelesen: 1.2, bestätigt: True


## 2026-12-09T20:31:13  heating_curve_level_m2  Schritt: restore
- Zielwert: 3
- HTTP: 200
- vorher: 4, zurückgelesen: 3, bestätigt: True


## 2026-12-09T20:33:13  operating_mode_m2  Schritt: identity
- Zielwert: 2
- HTTP: 200
- vorher: 2, zurückgelesen: 2, bestätigt: True


## 2026-12-09T20:33:57  operating_mode_m2  Schritt: change
- Zielwert: 1.0
- HTTP: 200
- vorher: 2, zurückgelesen: 1, bestätigt: True


## 2026-12-09T20:34:27  operating_mode_m2  Schritt: restore
- Zielwert: 2
- HTTP: 200
- vorher: 1, zurückgelesen: 2, bestätigt: True

