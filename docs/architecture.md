# Architekturentscheidung (Vorbereitung)

Stand: 2026-12-09. Die Bewertung stützt sich auf den tatsächlichen Quelltext des Optolink-Splitters (Commit `4d47ed5`), die openv-Dokumentation und die eigenen Heizungstests.

## Referenzprojekte

| Projekt | Lizenz | Rolle |
|---|---|---|
| [optolink-splitter](https://github.com/philippoo66/optolink-splitter) (philippoo66) | GPL-3.0 | Python, pyserial; VS2/300 (`optolinkvs2.py`) und KW/VS1 (`optolinkvs1.py`); MQTT und TCP (Port 65234); aktiv gepflegt |
| [openv](https://github.com/openv/openv) Wiki | im Repo nicht eindeutig geprüft | Geräte-IDs, Adresstabellen, Protokollbeschreibung |
| [vcontrold](https://github.com/openv/vcontrold) | GPL-3.0 (laut Projekt; vor Weitergabe prüfen) | C-Daemon, XML-Gerätedefinitionen, TCP-Schnittstelle |

### Erkenntnisse aus dem Splitter-Quelltext

- Das Protokoll ist klein: 300/VS2-Init `04`→`05`, `16 00 00`→`06`, Lesetelegramm `41 05 00 01 AAAA LL CRC`, Antwort mit vorangestelltem `06`; KW/VS1: `04`→`05`, Lesen `F7 AAAA LL`. Das wurde eigenständig nachvollzogen und gegen die Heizung bestätigt (`scripts/optolink_read_probe.py`).
- Hauptzweck des Splitters ist, den Optolink **gleichzeitig mit Vitoconnect** zu teilen. Das wird in diesem Projekt nicht benötigt.
- Konfiguration erfolgt über Python-Dateien (`settings_ini.py`, `poll_list.py`), globaler Zustand über Module; MQTT ist das zentrale Ausgabeziel.
- Der TCP-Server nimmt genau **einen** Client an (`listen(1)`), Befehle sind textbasiert.
- Das Programm enthält Schreibpfade (`write_datapoint`) im Kernmodul; in unserer Anwendung sollen diese per Konfiguration standardmäßig gesperrt sein.
- Für Gerät 0x20C8 sind keine fertigen Profile enthalten; Adressen kommen aus openv.

## Bewertung

| Kriterium | A: Splitter als Dienst + eigene API | B: Protokollschicht in eigener App | C: vcontrold + eigene API |
|---|---|---|---|
| Zuverlässigkeit | gute Protokollerfahrung, aber ein Hop mehr, Ein-Client-TCP, Neustartschleife | volle Kontrolle über Timeouts/Retry/Queue; muss selbst getestet werden | bewährt, aber C-Daemon, eigener Fehler-/Neustartpfad |
| Wartbarkeit | Updates des Upstream einspielen, Konfig in Python-Dateien | ein Prozess, ein Codebestand, YAML-Profile | zusätzliche XML-Konfig + Build-Abhängigkeit |
| Entwicklungsaufwand | niedrig bis mittel | mittel (Protokoll ≈ 150 Zeilen, Mock-Transport einfach) | mittel, Gerät 0x20C8 ohne Standardprofil |
| Ressourcen | zwei Prozesse, MQTT-Code mit geladen | ein Prozess, minimal | zwei Prozesse (C klein) |
| Lizenz | GPL-3.0 nur beim Linken/Kopieren relevant; als separater Prozess unkritisch | eigene Implementierung → freie Lizenzwahl; **kein Code-Übernehmen** aus dem Splitter nötig | GPL, separater Prozess |
| Modelle | breit durch Community | durch YAML-Profile erweiterbar (Adressen aus openv) | breit, XML pro Gerät |
| Fehlerbehandlung | begrenzt steuerbar | vollständig kontrollierbar (Prioritäten, Read-back, Write-Sperre) | über Textprotokoll begrenzt |
| Langfristige Kompatibilität | abhängig von Upstream-Schnittstelle | unabhängig | Projekt wenig aktiv |

## Empfehlung

**Variante B in der Ausprägung „eigene, schlanke Protokollschicht“:**

1. Die Protokollschicht (Transport, 300-Telegramme, optional KW) wird neu und original geschrieben. Das ist für ein 4800-Baud-Protokoll mit zwei Telegrammtypen überschaubar und vermeidet die GPL-Bindung an den Splitter-Code. Der Splitter bleibt **Referenz** (Verhalten, Zeitfenster, Sonderfälle).
2. Datenpunkte liegen ausschließlich in YAML-Profilen (`profiles/`), nicht im Code. Das Profil für `0x20C8` ist bereits vorhanden.
3. Schreibzugriffe sind in der Protokollschicht standardmäßig nicht aktivierbar, bis sie ausdrücklich freigegeben und pro Datenpunkt verifiziert sind. In dieser Phase existiert kein Schreibcode.
4. Ein einziger Kommunikationsmanager mit Queue serialisiert alle Zugriffe; API und Poller sprechen nur mit dem Cache (siehe Auftrag Phase 4).
5. Variante A bleibt als Rückfallebene dokumentiert, falls später Vitoconnect parallel betrieben werden soll (der eigentliche Mehrwert des Splitters).

Die Entscheidung wird erst nach der Freigabe für die Gateway-Entwicklung endgültig getroffen.

## Lizenzhinweise

- Der Splitter ist **GPL-3.0**. Wird dessen Code kopiert oder angepasst und weitergegeben, muss das Gesamtwerk ebenfalls unter GPL-3.0 stehen und der Quelltext bereitgestellt werden. Ein separat laufender Splitter-Prozess ist davon in der Regel nicht betroffen.
- Dieses Repository enthält **keinen** Code aus dem Splitter. `scripts/optolink_read_probe.py` ist eine eigene Implementierung nach dem öffentlich dokumentierten Protokoll.
- Adressen/Faktoren stammen aus der openv-Wiki-Dokumentation; vor einer Veröffentlichung ist die Lizenzlage der Wiki-Inhalte zu klären und die Quelle anzugeben.
- Eine Lizenz für dieses Repository ist noch nicht gewählt.
