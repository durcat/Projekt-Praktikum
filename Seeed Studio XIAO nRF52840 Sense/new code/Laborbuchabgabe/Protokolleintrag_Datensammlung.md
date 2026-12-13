# Datensammlung mit dem Wackelstein-Sensor

**Programme:** `Board/code.py` (läuft auf dem Seeed XIAO nRF52840 Sense im Stein) und `messen.py` (läuft am Mac)
**Stand des Codes:** 26.11.2026

## Überblick

Der Bewegungssensor (IMU LSM6DS3TR-C) auf dem Board misst Drehrate und Beschleunigung in je drei Achsen. Das Board schickt nur die rohen Zahlen per Bluetooth an den Mac. Erst `messen.py` rechnet sie um und schreibt pro Messung eine CSV-Datei.

```
IMU (misst) → FIFO (Zwischenspeicher) → code.py (Board) → Bluetooth → messen.py (Mac) → CSV
```

**Bedienung:**

1. `messen.command` starten, das Programm verbindet sich selbst mit dem Board.
2. Messung starten, z. B. `-k -csv messung1` (Kiko, Eisenstab 20 mm) oder `-j -15 -csv messung1` (Janosch, 15 mm).
3. Stein ruhig liegen lassen, bis „Kalibriert“ erscheint (etwa 1 bis 2 s).
4. Stein andrehen.
5. `end` eingeben. Die Datei landet in `messungen/messung1_kiko_20mm.csv`.

## 1. Board: code.py

Das Board misst, sammelt kurz und sendet. Es speichert nichts und rechnet nichts um.

```
Sensor einschalten, prüfen (WHO_AM_I), Grundeinstellungen setzen
wiederhole:
    warten, bis der Mac verbunden ist → Sensor an (416 Hz, ±16 g, ±2000 °/s)
    solange verbunden:
        START → FIFO leeren und starten, Zähler idx = 0, Einstellungen und Akku an den Mac
        STOP  → FIFO aus, Anzahl der Messpunkte an den Mac
        während der Messung:
            k = ganze Messpunkte im FIFO
            wenn ein Paket voll ist (spätestens nach 0,1 s):
                n Messpunkte aus dem FIFO lesen
                senden: [idx, Board-Zeit, k | gx gy gz ax ay az, …]
                idx = idx + n
            alle 10 s: Akkuspannung senden
            FIFO fast voll (Funk zu langsam): FIFO neu starten, Lücke melden
    Verbindung weg → Sensor schlafen legen
```

- **FIFO:** Der Sensor misst selbstständig im festen Takt und legt die Werte in seinen eigenen Zwischenspeicher (4 KB, bei 416 Hz etwa 0,8 s). Das Board holt sie blockweise ab, der Messtakt hängt also nicht am Programm.
- **Datenpaket:** Ein Messpunkt sind 6 Rohzahlen (int16) `gx gy gz ax ay az`. Davor steht die laufende Nummer `idx` des ersten Messpunkts, die Board-Uhr in µs und der FIFO-Füllstand. Fehlen Nummern, sind Werte verloren gegangen.
- **Warum laufend senden:** 416 Messpunkte/s × 12 Byte sind 5 kB/s. Dafür reicht weder der FIFO noch der Arbeitsspeicher des Boards.
- **Warum 416 Hz:** Die schnellste Bewegung des Steins, das Kippen, liegt bei etwa 7 Hz.

## 2. Mac: messen.py

`messen.py` sammelt während der Messung die Pakete und macht beim Speichern (`end`) daraus die CSV.

```
verbinden, Befehl eingeben → START ans Board
während der Messung: Pakete zerlegen, Rohwerte, Nummern und Zeitmarken sammeln
                     live prüfen, ob der Stein ruhig liegt → „Kalibriert“
bei end → STOP ans Board, dann:
    1. Zeitachse    Board-Zeit über Messpunktnummer (Ausgleichsgerade) → echte Messrate
    2. Umrechnen    Rohwert × Empfindlichkeit → m/s² und rad/s
    3. Kalibrieren  erste ruhige Sekunde suchen → Gyro-Nullpunkt, Senkrechte
    4. Lage         Drehrate aufintegrieren, in Ruhephasen mit der Schwerkraft nachkorrigieren
    5. Größen       Kipp-, Roll-, Drehwinkel, Spin, Position
    6. CSV schreiben
```

1. **Zeitachse:** Der Takt des Sensors liegt gut 1 % neben 416 Hz (z. B. gemessen 421,7 Hz), die Uhr des Boards ist quarzgenau. Aus den Zeitmarken der Pakete ergibt sich die echte Zeit jedes Messpunkts.
2. **Umrechnen:** Beschleunigung = Rohwert · 0,488 mg (1 g = 9,80665 m/s²), Drehrate = Rohwert · 70 m°/s. Das Board sitzt kopfüber im Stein, deshalb werden y und z umgedreht.
3. **Kalibrieren:** „Ruhig“ heißt: Das Gyroskop streut unter 0,015 rad/s und der Betrag der Beschleunigung unter 0,15 m/s². Der Mittelwert des Gyroskops in dieser Sekunde ist sein Nullpunkt und wird abgezogen. Die mittlere Beschleunigung zeigt die Senkrechte, auf sie wird die z-Achse gedreht. So wird auch ein leicht schief eingebautes Board ausgeglichen.
4. **Lage:** Während der Bewegung zählt nur das Gyroskop, weil die Beschleunigung des Schwerpunkts die Senkrechte verfälschen würde. Gerechnet wird von der Ruhephase aus vorwärts und rückwärts, damit auch eine Bewegung vor der Ruhephase stimmt.
5. **Position:** Rollen ohne Gleiten: Der Stein dreht sich in jedem Moment um seinen Kontaktpunkt p, der Sensor am Ort s bewegt sich also mit v = ω × (s − p). Das wird aufintegriert. Die Form der Unterseite kommt aus dem Steinmodell in `stein.py` (passend zur Eisenstablänge).

Geht beim Auswerten etwas schief, werden die Rohdaten unverändert als `…_roh.csv` gesichert.

## 3. Aufbau der CSV

Die CSV enthält alles ab START, also auch die Ruhephase am Anfang. Oben stehen Kopfzeilen mit `#`, z. B.:

```
# name,probemessung1
# person,janosch
# eisenstab_mm,20
# rate_nominal_hz,416
# rate_gemessen_hz,421.7169
# messwerte,10086
# verloren,0
# kalibrierung_ruhig,ja
# gyro_offset_rad_s,0.01738,0.04259,-0.01100
# einbau_korrektur_grad,8.14
# akku_v,3.777
```

Darunter steht eine Zeile pro Messpunkt:

| Spalte | Bedeutung | Einheit |
|---|---|---|
| `t_s` | Zeit ab Start | s |
| `ax_m_s2`, `ay_m_s2`, `az_m_s2` | Beschleunigung (mit Schwerkraft) | m/s² |
| `wx_rad_s`, `wy_rad_s`, `wz_rad_s` | Drehrate, Nullpunkt abgezogen | rad/s |
| `kipp_grad` | Kippen von Spitze zu Spitze | ° |
| `roll_grad` | Rollen von Seite zu Seite | ° |
| `dreh_grad` | Richtung der langen Achse von oben, fortlaufend | ° |
| `spin_rad_s` | Drehrate um die Senkrechte | rad/s |
| `x_mm`, `y_mm` | Position des Sensors auf dem Boden | mm |

Achsen (Körpersystem des Steins): x lange Achse (+x = Spitze gegenüber der USB-Buchse), y quer, z nach oben. Winkel und Position sind in der Ruhephase der Kalibrierung null.

## 4. Was aus dem Datenblatt kommt

Datenblatt des Sensors auf dem Board: STMicroelectronics, *LSM6DS3TR-C iNEMO inertial module*, DocID030071 Rev. 3 (2017), [st.com](https://www.st.com/resource/en/datasheet/lsm6ds3tr-c.pdf). Daraus stammen:

- I²C-Adresse 0x6A, Erkennung über WHO_AM_I (Register 0x0F, Antwort 0x6A), I²C mit 400 kHz (`code.py`)
- Registeradressen und Bitmuster für Messrate und Messbereich: 416 Hz = `0110`, ±16 g = `01`, ±2000 °/s = `11` (`code.py`)
- Grundeinstellungen in CTRL3_C: Reset, BDU (nie halb alte, halb neue Werte), Adresse zählt beim Lesen weiter (`code.py`)
- FIFO: Größe 4 KB, FIFO-Modus „hält an, wenn voll“, Füllstand und Position im Muster aus FIFO_STATUS1–4, Ausgang FIFO_DATA_OUT (`code.py`)
- Reihenfolge im FIFO: erst Gyroskop, dann Beschleunigung, also `gx gy gz ax ay az` (`code.py`, `messen.py`)
- Empfindlichkeit für die Umrechnung: 0,488 mg pro Bit bei ±16 g und 70 m°/s pro Bit bei ±2000 °/s (`messen.py`)

Nicht aus dem Datenblatt, sondern aus der Board-Doku von Seeed (Wiki): der eigene Strom-Pin des Sensors (`IMU_PWR`), der Spannungsteiler 1 MΩ / 510 kΩ für die Akkumessung und der Ladestatus-Pin.

Selbst bestimmt und nicht aus einer Doku: die echte Messrate (aus den Daten), die Ruhegrenzen für die Kalibrierung (aus alten Messungen) und die Wahl von 416 Hz.
