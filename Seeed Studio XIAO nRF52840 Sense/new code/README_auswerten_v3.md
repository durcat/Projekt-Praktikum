# Auswertung, Version 3: Schwerpunkt-Korrektur zum Ein- und Ausschalten

Stand 10.12.2026. Neu angelegt neben Version 1 und 2. `auswerten.py`, `auswerten_v2.py`,
`bericht.py`, `stein.py`, alle Startdateien und die Ergebnisse in `auswertung/` und
`auswertung_v2/` sind **unverändert**.

## Worum es geht

Der Beschleunigungssensor sitzt nicht im Schwerpunkt des Steins, sondern ein paar Millimeter
daneben (Hebelarm r). Weil der Stein ein starrer Körper ist, misst der Sensor beim Schaukeln und
Drehen zusätzlich

    a_Sensor = a_Schwerpunkt + α × r + ω × (ω × r)

mit ω aus dem Gyroskop und α = dω/dt. Umgestellt ergibt das die Beschleunigung im Schwerpunkt.
Das Gyroskop braucht keine Korrektur, ω ist auf dem ganzen Stein gleich.

## Was neu ist

| Datei | Was | Warum |
|---|---|---|
| `schwerpunkt_korrektur.py` | die Korrektur selbst, die Schätzung des Hebelarms aus den Messdaten (kleinste Quadrate gegen die Rollbedingung) und das gemessene Kraftverhältnis am Auflagepunkt | separat, damit man sie ein- und ausschalten kann und die Physik an einer Stelle steht |
| `auswerten_v3.py` | rechnet wie `auswerten_v2.py`, mit dem Schalter `SCHWERPUNKT_KORREKTUR = True/False` und der Einstellung `HEBELARM_MM` oben in der Datei | `auswerten_v2.py` sollte nicht überschrieben werden |
| `bericht_v3.py` | Text zu Bild 9, eine Prüfung zur Korrektur, und im Bericht steht oben und in der Fußzeile, ob korrigiert wurde | `bericht.py` bleibt unverändert und wird weiter benutzt |
| `auswerten_v3.command` / `auswerten_v3.bat` | Startdateien für Version 3 (Mac / Windows) | die alten Startdateien bleiben, wie sie sind |
| `auswertung_v3/` | entsteht beim ersten Start, mit zwei Unterordnern (siehe unten) | Ergebnisse mit und ohne Korrektur liegen getrennt nebeneinander |

## Benutzen

Oben in `auswerten_v3.py`:

```python
SCHWERPUNKT_KORREKTUR = True     # True: Beschleunigung im Schwerpunkt, False: wie gemessen (Version 2)
HEBELARM_MM = (-3.2, 5.5, -1.2)  # Sensor minus Schwerpunkt, Körpersystem des Steins, in mm
```

Dann wie bisher starten:

```bash
./auswerten_v3.command --alle          # mit der Einstellung oben
./auswerten_v3.command --alle --ohne   # einmal ohne Korrektur, egal was oben steht
./auswerten_v3.command --alle --mit    # einmal mit Korrektur
```

Die Ergebnisse landen je nach Schalter in

- `auswertung_v3/mit_schwerpunktkorrektur/`
- `auswertung_v3/ohne_schwerpunktkorrektur/`

So überschreibt der eine Lauf den anderen nie, und man kann beide Ordner nebeneinander öffnen.
Jedes Bild sagt in der Fußzeile, jeder Bericht oben im Kasten, ob korrigiert wurde.

`HEBELARM_MM` kann sein:

- `(x, y, z)`: fester Wert in mm. Voreingestellt ist das Mittel der Schätzung aus 20 Messungen
  (26.11. und 03.12.2026). Besser: einmal nachmessen (Mitte des IMU-Chips, im Körpersystem des
  Steins, minus Schwerpunkt `(0; 0; z_S)` aus `stein.py`, beim 20-mm-Stab z_S = −5,6 mm).
- `"geschaetzt"`: aus jeder Messung selbst geschätzt.
- `"modell"`: die Annahme aus `stein.py` (Mitte der Tasche, `(0; 0; −2,5)` mm).

Körpersystem: x lange Achse (+x zur Spitze gegenüber der USB-Buchse), y quer, z nach oben.

## Was sich mit der Korrektur ändert und was nicht

**Gleich bleiben** Winkel, Spin, Energien, Umkehrzeit, K, Simulation und alle Zahlen aus
Version 2. Sie kommen nur aus dem Gyroskop. Die Beschleunigung wird dafür nur in Ruhe
gebraucht (für die Senkrechte), und in Ruhe ist die Korrektur null. Geprüft: Alle Zahlen in
`ergebnis.json` sind mit und ohne Korrektur identisch zu Version 2.

**Anders** ist alles, was die Beschleunigung während der Bewegung zeigt:

- Bild 1 (b): Beschleunigung im Schwerpunkt, grau dahinter die Werte am Sensor.
- **Bild 9 (neu)**: (a) bis (c) die Beschleunigung ohne Schwerkraft am Sensor, im Schwerpunkt und
  aus der Rollbedingung vorhergesagt, (d) wie groß Tangential- und Zentripetalanteil sind,
  (e) wie viel Haftreibung der Stein laut Messung braucht. Das geht, weil die Kraft des Tisches
  auf den Stein M mal der Beschleunigung im Schwerpunkt (mit Schwerkraftanteil) ist.
- Gesamtbericht: neue Seite mit dem geschätzten Hebelarm für jede Messung (`hebelarm.png`) und
  wie stark die Abweichung von der Rollbedingung mit Korrektur sinkt.
- `ergebnis.json` / `zusammenfassung.csv`: neue Spalten `hebelarm_*`,
  `rollbedingung_abweichung_*`, `korrektur_*`, `reibung_gemessen_*`.

## Was der Test ergeben hat (10.12.2026, Messungen vom 26.11. und 03.12.)

- Der Sensor sitzt laut Schätzung etwa **(−3,2 | 5,5 | −1,2) mm** neben dem Schwerpunkt, also
  vor allem gut 5 mm seitlich (y). Die Annahme in `stein.py` war (0 | 0 | −2,5) mm. y und z sind
  von Messung zu Messung gut reproduzierbar (±0,5 mm), x streut stärker (±1,8 mm).
- Mit Korrektur passt die Beschleunigung besser zur Rollbedingung, siehe Gesamtbericht.

## Grenzen

- Die Schätzung des Hebelarms setzt Rollen ohne Gleiten und die Form der Unterseite aus
  `stein.py` voraus. r_z hängt an der Schwerpunkthöhe des Modells.
- α entsteht durch Ableiten des Gyroskops (Savitzky-Golay, 0,08 s). Das Fenster steht als
  `GLAETTUNG_S` in `schwerpunkt_korrektur.py`.
- `SENSOR_MM` in `stein.py` (für die Position in Bild 8) ist nicht angepasst, weil
  `stein.py` unverändert bleiben soll und auch `messen.py` es benutzt.
