# Datenaufnahme am Wackelstein: Board-Code und Messprogramm

- **Projekt:** Dynamik keltischer Wackelsteine, Projektpraktikum WS 2026/27, Universität Ulm
- **Inhalt:** Wie die Bewegung des Wackelsteins gemessen und als CSV-Datei gespeichert wird
- **Code:** `Board/code.py` (auf dem Board, Version `wackelstein-1`), `messen.py` und `stein.py` (am Mac), Stand 26.11.2026
- **Ablage:** Ordner `Seeed Studio XIAO nRF52840 Sense/new code/`, Code hängt an diesem Eintrag
- **Erprobt:** 26.11.2026 (7 Testmessungen) und 03.12.2026 (Messreihe 1, 30 Messungen)

## 1. Ziel

Die Bewegung des Wackelsteins (Drehrate, Beschleunigung, Lage, Spin) soll zeitaufgelöst gemessen werden, ohne den Stein durch ein Kabel zu stören. Dafür sitzt ein Funk-Sensorboard im Stein. Ergebnis jeder Messung ist eine CSV-Datei, aus der später die Umkehrzeit nach Garcia & Hubbard [3] bestimmt wird (`auswerten.py`, eigener Eintrag).

## 2. Material und Geräte

| Teil | Angabe | Bemerkung |
|---|---|---|
| Sensorboard | Seeed Studio XIAO nRF52840 Sense | Mikrocontroller nRF52840 mit Bluetooth LE, IMU LSM6DS3TR-C auf der Platine [1, 2] |
| Akku | LiPo 3,7 V, 250 mAh (akyga AKY0106, LP502030) | an BAT+ / BAT− des Boards angeschlossen (Foto `Sensor.jpeg`) |
| Wackelstein | 3D-Druck (PLA), CAD `3D Model/wackelstein_v4.f3d`, Deckel `Deckel_v4.f3d` | Maße in Abb. 2 |
| Ballast | 2 Stahlstäbe, Ø 10 mm, Länge h = 20 mm | stecken 10 mm tief im Stein |
| Unterlage | glatte, waagrechte Platte | für Kalibrierung und Messung |
| Rechner | Mac mit Bluetooth LE | unter Windows geht `messen.bat` genauso |
| Software Board | CircuitPython mit Bibliothek `adafruit_ble` | Version steht in `CIRCUITPY/boot_out.txt`: ________ |
| Software Mac | Python ab 3.10, Pakete aus `requirements.txt` | numpy ≥ 1.26, scipy ≥ 1.11, pandas ≥ 2.0, matplotlib ≥ 3.8, bleak ≥ 0.22, prompt_toolkit ≥ 3.0 |

Fotos der Teile: `Bilder für ELabbook/Bauteile.jpeg` (alle Bauteile) und `Sensor.jpeg` (Board mit Akku).

## 3. Aufbau

### 3.1 Schaltung (Abb. 1, Anhang `Abb1_Blockschaltbild.png`)

Bis auf den Akku sitzt alles fertig auf der Platine. Angeschlossen wird nur der Akku an BAT+ / BAT−. Die IMU hängt über I²C (400 kHz, Adresse 0x6A) am Mikrocontroller und hat einen eigenen Versorgungspin `IMU_PWR`. Die Akkuspannung wird über einen Spannungsteiler 1 MΩ / 510 kΩ am Analogeingang gemessen [2]:

$$U_\text{Akku} = \frac{N_\text{ADC}}{65535}\cdot U_\text{ref}\cdot\frac{1510}{510},\qquad U_\text{ref} \approx 3{,}3\ \mathrm{V}$$

### 3.2 Einbau und Koordinatensystem (Abb. 2, Anhang `Abb2_Stein_Achsen.png`)

- Das Board liegt **kopfüber** (Bauteilseite nach unten) in der Tasche in der Mitte des Steins, die USB-Buchse zeigt zur −x-Spitze. Der Akku liegt in derselben Tasche, darüber der Deckel.
- **Körpersystem des Steins:** Ursprung in der Mitte der flachen Oberseite, x lange Achse (+x = Spitze gegenüber der USB-Buchse), y quer, z nach oben.
- Wegen der Kopfüber-Lage gilt für die Achsen des Sensors: x bleibt, y und z wechseln das Vorzeichen (Matrix K in Gl. 1).
- Ort des IMU-Chips: angenommen in der Mitte der Tasche, (0 | 0 | −8,1) mm. Er geht nur in die Position ein (Gl. 7).
- Steindaten für h = 20 mm (aus dem Fusion-Modell, stehen in `stein.py`): Masse 99,3 g, Schwerpunkt z = −5,6 mm, Unterseite halbes Ellipsoid mit A = 81,25 mm, B = C = 19,5 mm. Der Trägheitstensor steht in `stein.py` (`FUSION_TABELLE`).
- Offener Punkt: `stein.py` nennt als Quelle `wackelstein_v6`, im Ordner `3D Model` liegt `wackelstein_v4.f3d`. Welche Version gedruckt wurde, ist noch zu prüfen.

## 4. Einrichten (einmalig)

1. Board per USB-C anstecken, es erscheint als Laufwerk **CIRCUITPY**. `Board/code.py` dorthin kopieren (als `code.py`). In `CIRCUITPY/lib` muss `adafruit_ble` liegen (sonst `circup install adafruit_ble`). Das Board startet neu und meldet sich per Bluetooth als **Wackelstein**.
2. Am Mac `messen.command` doppelklicken. Beim ersten Start werden fehlende Pakete in die Umgebung `~/venvs/science` installiert (braucht Internet). Von Hand: `~/venvs/science/bin/python -m pip install -r requirements.txt`.
3. Beim ersten Start fragt macOS nach Bluetooth für das Terminal: erlauben (Systemeinstellungen → Datenschutz & Sicherheit → Bluetooth).
4. Akku vor dem Messen über USB-C laden. Unter etwa 3,7 V bricht die Spannung beim Funken ein, dann kann der Datenstrom abreißen.

## 5. Durchführung einer Messung

1. Stein mit Board auf die waagrechte Unterlage legen, USB abziehen.
2. `messen.command` starten. Es muss erscheinen: `Verbunden mit dem Board. Akku … V (etwa … %)` und `Bereit`.
3. Messung starten: `-k -csv NAME` (Kiko, Stäbe 20 mm) oder `-j -LÄNGE -csv NAME` (Janosch, z. B. `-j -15 -csv messung1`). Die Datei heißt `messungen/NAME_PERSON_LÄNGEmm.csv`. Gibt es sie schon, wird `_2`, `_3` … angehängt, es wird also nichts überschrieben.
4. Stein nicht berühren, bis `Kalibriert (Gyro-Nullpunkt …, Sensor in Ruhe um … ° geneigt)` erscheint (nach etwa 1,3 s Ruhe).
5. Stein andrehen und loslassen. Das Terminal zeigt alle 2 s Spin, Wackeln, Anzahl der Messwerte und verlorene Werte.
6. Wenn der Stein ruht: `end` eingeben. Das Programm rechnet und zeigt eine Zusammenfassung (Dauer, Messrate, verloren, Spin-Bereich, Umkehr ja/nein).
7. Sonstige Befehle: `abbruch` (Messung verwerfen), `akku`, `hilfe`, `exit`.

**Nach jeder Messung prüfen und notieren:** `verloren` = 0? `kalibrierung_ruhig` = ja? Gab es Warnungen mit `!!` im Terminal?

## 6. Funktionsweise des Codes (symbolisch)

```
IMU (misst) → FIFO (Zwischenspeicher) → code.py (Board) → Bluetooth → messen.py (Mac) → CSV
```

### 6.1 Board: code.py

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
- **Datenpaket** (little-endian): Kopf `'D', n, idx, t_us, fifo` (12 Byte), danach n Messpunkte zu je 6 Rohwerten int16 `gx gy gz ax ay az`. `idx` ist die laufende Nummer des ersten Messpunkts, `t_us` die Board-Uhr in µs, `fifo` der Füllstand. Fehlen Nummern, sind Werte verloren. Textpakete: `'T', Länge, Text` (Start-Info, Akku, Lücken, Fehler).
- **Warum laufend senden:** 416 Messpunkte/s × 12 Byte sind 5 kB/s. Dafür reichen weder der FIFO noch der Arbeitsspeicher des Boards.

### 6.2 Mac: messen.py

```
verbinden, Befehl eingeben → START ans Board
während der Messung: Pakete zerlegen, Rohwerte, Nummern und Zeitmarken sammeln
                     live prüfen, ob der Stein ruhig liegt → „Kalibriert“
bei end → STOP ans Board, dann:
    1. Zeitachse    Board-Zeit über Messpunktnummer (Ausgleichsgerade) → echte Messrate   (Gl. 2)
    2. Umrechnen    Rohwert × Empfindlichkeit → m/s² und rad/s                           (Gl. 1)
    3. Kalibrieren  erste ruhige Sekunde → Gyro-Nullpunkt, Senkrechte, Einbaukorrektur    (Gl. 3, 4)
    4. Lage         Drehrate aufintegrieren, in Ruhephasen mit der Schwerkraft korrigieren  (Gl. 5)
    5. Größen       Kipp-, Roll-, Drehwinkel, Spin, Position                              (Gl. 6, 7)
    6. CSV schreiben (geht etwas schief: Rohdaten als …_roh.csv sichern)
```

## 7. Auswertegleichungen

**Umrechnung der Rohwerte.** N sind die Rohwerte (int16), $g_n = 9{,}80665\ \mathrm{m/s^2}$. Die Empfindlichkeiten stammen aus dem Datenblatt [1].

$$\vec a = 0{,}488\cdot 10^{-3}\cdot g_n\cdot K\vec N_a,\qquad \vec\omega = 70\cdot 10^{-3}\cdot\frac{\pi}{180}\cdot K\vec N_\omega,\qquad K = \mathrm{diag}(1,-1,-1) \tag{1}$$

Probe: 1 g entspricht 2049 LSB, 1 rad/s entspricht 818,5 LSB.

**Zeitachse.** Jedes Paket liefert eine Zeitmarke: Messpunkt Nummer $k_j = \mathrm{idx} + \mathrm{fifo} - 1$ lag zur Board-Zeit $t_j$ im FIFO. Durch alle Zeitmarken wird eine Ausgleichsgerade gelegt (kleinste Quadrate). Die Steigung ist für alle gleich, nach einer Funklücke bekommt jedes lückenlose Stück s einen eigenen Achsenabschnitt.

$$t_j = t_{0,s} + k_j\cdot\Delta t \quad\Rightarrow\quad f_\text{gem} = \frac{1}{\Delta t},\qquad t_k = k\cdot\Delta t \tag{2}$$

Nötig, weil der Sensor-Takt etwa 1,4 % neben 416 Hz liegt, die Board-Uhr aber quarzgenau ist. Gibt es weniger als 20 Zeitmarken oder weniger als 1 s Daten, wird mit 416 Hz gerechnet.

**Kalibrierung.** Gesucht wird das erste 1-s-Fenster (in Schritten von 0,1 s, die ersten 0,3 s ausgenommen), in dem der Stein ruht:

$$\max_i \sigma(\omega_i) \lt 0{,}015\ \mathrm{rad/s} \quad\text{und}\quad \sigma(|\vec a|) \lt 0{,}15\ \mathrm{m/s^2} \tag{3}$$

Der Mittelwert des Gyroskops in diesem Fenster ist sein Nullpunkt $\vec\omega_0$ und wird von allen Werten abgezogen. Die mittlere Beschleunigung zeigt die Senkrechte $\hat g$. Damit die Senkrechte genau auf z liegt, werden alle Werte um die Achse $\hat n$ mit dem Winkel $\beta$ gedreht (Einbaukorrektur):

$$\hat n = \frac{\hat g\times\hat z}{|\hat g\times\hat z|},\qquad \beta = \operatorname{atan2}\left(|\hat g\times\hat z|,\ \hat g\cdot\hat z\right) \tag{4}$$

**Lage.** Die Lage ist ein Quaternion $q_k$ (Drehung Körper → Welt). In der Ruhephase ist $q = 1$, von dort wird vorwärts und rückwärts integriert (rückwärts: $t \to -t$, $\vec\omega \to -\vec\omega$):

$$\vec\Omega_k = \frac{\vec\omega_{k-1}+\vec\omega_k}{2} + c_k\cdot(\hat a_k\times\hat u_k),\qquad q_k = q_{k-1}\otimes\left(\cos\frac{\Omega_k\Delta t}{2},\ \frac{\vec\Omega_k}{\Omega_k}\sin\frac{\Omega_k\Delta t}{2}\right) \tag{5}$$

Dabei ist $\hat u_k$ die Senkrechte, wie sie die bisherige Lage im Körpersystem sieht, und $\hat a_k$ die gemessene. Die Korrektur $c_k = 1\ \mathrm{s^{-1}}$ wirkt nur in Ruhephasen (Fenster 0,3 s: Drehrate höchstens 0,05 rad/s, Streuung des Beschleunigungsbetrags unter 0,08 m/s²), sonst ist $c_k = 0$. In Bewegung zählt also nur das Gyroskop, weil die Beschleunigung des Schwerpunkts die Senkrechte verfälschen würde.

**Winkel und Spin.** Mit der Drehmatrix R aus $q$ und der Welt-Senkrechten im Körpersystem $\hat u$:

$$\hat u = R^\mathsf{T}\hat z,\qquad \theta_\text{kipp} = \arcsin u_x,\qquad \varphi_\text{roll} = \arcsin u_y,\qquad \psi_\text{dreh} = \operatorname{atan2}(R_{yx}, R_{xx}),\qquad n_\text{spin} = \vec\omega\cdot\hat u \tag{6}$$

Der Drehwinkel wird über mehrere Umdrehungen stetig fortgesetzt und ist in der Ruhephase 0.

**Position.** Annahme Rollen ohne Gleiten: Der Stein dreht sich in jedem Moment um den Kontaktpunkt $\vec p$ mit dem Boden. Für die Ellipsoid-Unterseite und den Sensorort $\vec s$ gilt:

$$\vec p = -\frac{D\hat u}{\sqrt{\hat u\cdot D\hat u}},\quad D = \mathrm{diag}(A^2,B^2,C^2),\qquad \vec v = R\left(\vec\omega\times(\vec s-\vec p)\right),\qquad \vec r(t) = \int_0^t \vec v\ \mathrm{d}t' \tag{7}$$

Integriert wird mit der Trapezregel, Position 0 ist der Ort in der Ruhephase.

## 8. Einstellungen und woher sie kommen

| Größe | Wert | Herkunft |
|---|---|---|
| Messrate (ODR) | 416 Hz, Bitmuster `0110` | Wert gewählt (Kippschwingung etwa 7 Hz, Funk schafft es), Bitmuster aus Datenblatt [1] |
| Messbereich Beschleunigung | ±16 g, Bitmuster `01` | gewählt, Bitmuster [1] |
| Messbereich Drehrate | ±2000 °/s, Bitmuster `11` | gewählt, Bitmuster [1] |
| Empfindlichkeit | 0,488 mg/LSB und 70 m°/s pro LSB | Datenblatt [1] |
| I²C | 400 kHz, Adresse 0x6A, Kennung WHO_AM_I (0x0F) = 0x6A | Datenblatt [1] |
| CTRL3_C | Reset, BDU (nie halb alte, halb neue Werte), Adresse zählt beim Lesen weiter | Datenblatt [1] |
| FIFO | 4 KB, Modus „hält an, wenn voll“, Füllstand aus FIFO_STATUS1–4, Reihenfolge erst Gyroskop, dann Beschleunigung | Datenblatt [1], Abschnitt 5.5 |
| Neustart des FIFO | ab 1800 Werten (etwa 0,72 s) oder 0,25 s ohne Daten | gewählt |
| Paketgröße | so viele Messpunkte, wie in ein Bluetooth-Paket passen (beim Mac meist 182 Byte, also 14), spätestens alle 0,1 s | gewählt |
| Bluetooth-Verbindungsintervall | 15 ms beim Messen, 100 ms in Pausen | gewählt (Durchsatz bzw. Strom sparen) |
| Strom-Pin `IMU_PWR`, Spannungsteiler, `READ_BATT_ENABLE` = LOW | 1 MΩ / 510 kΩ | Seeed-Wiki [2] |
| Ruhegrenzen Kalibrierung | 0,015 rad/s und 0,15 m/s² | aus alten Messungen (Ruhestreuung etwa 0,003 rad/s und 0,03 m/s²) |
| Ruhegrenzen Lagekorrektur | 0,05 rad/s und 0,08 m/s², Fenster 0,3 s | gewählt (`stein.py`) |
| Normfallbeschleunigung | 9,80665 m/s² | Bezug der Einheit g im Datenblatt [1] |

## 9. Aufbau der CSV-Datei

Die CSV enthält alles ab START, also auch die Ruhephase am Anfang. Oben stehen Kopfzeilen mit `#`, Beispiel aus Messreihe 1:

```
# name,messreihe1_messung01
# person,kiko
# eisenstab_mm,20
# datum,2026-12-03 12:23:51
# board,wackelstein-1
# rate_nominal_hz,416
# rate_gemessen_hz,421.7677
# bereich_g,16
# bereich_dps,2000
# messwerte,10537
# verloren,0
# kalibrierung_von_s,5.349
# kalibrierung_bis_s,6.335
# kalibrierung_ruhig,ja
# gyro_offset_rad_s,0.01744,0.04192,-0.01180
# einbau_korrektur_grad,7.23
# akku_v,4.061
# modell,Fusion-Tabelle
```

Darunter eine Zeile pro Messpunkt (Achsen im Körpersystem des Steins):

| Spalte | Bedeutung | Einheit | Gl. |
|---|---|---|---|
| `t_s` | Zeit ab Start | s | 2 |
| `ax_m_s2`, `ay_m_s2`, `az_m_s2` | Beschleunigung (mit Schwerkraft) | m/s² | 1, 4 |
| `wx_rad_s`, `wy_rad_s`, `wz_rad_s` | Drehrate, Nullpunkt abgezogen | rad/s | 1, 3, 4 |
| `kipp_grad` | Kippen von Spitze zu Spitze | ° | 6 |
| `roll_grad` | Rollen von Seite zu Seite | ° | 6 |
| `dreh_grad` | Richtung der langen Achse von oben, fortlaufend | ° | 6 |
| `spin_rad_s` | Drehrate um die Senkrechte | rad/s | 6 |
| `x_mm`, `y_mm` | Position des Sensors auf dem Boden | mm | 7 |

## 10. Ergebnisse der Erprobung

| Tag | Messungen | Dauer je Messung | gemessene Rate | verloren | Akku |
|---|---|---|---|---|---|
| 26.11.2026 | 7 Testmessungen (kiko) | 2 bis 34 s | 421,68 bis 421,76 Hz | einmal 309 Werte (`testmessung4`) | 3,55 bis 3,75 V |
| 03.12.2026 | 30 Messungen, Messreihe 1 (kiko) | 14 bis 27 s, Mittel 18 s | 421,78 Hz, Streuung 0,007 Hz | einmal 316 Werte (`messung23`), sonst 0 | 4,05 bis 4,06 V |

- Die echte Messrate liegt reproduzierbar 1,4 % über dem Nennwert 416 Hz. Ohne Gl. 2 wären alle Zeiten um 1,4 % zu lang.
- Der Gyro-Nullpunkt ist über die Messreihe stabil, etwa (0,017 | 0,042 | −0,012) rad/s.
- Die Einbaukorrektur liegt am 03.12. bei 7,2° bis 7,6°: Das Board sitzt etwa 7° schräg in der Tasche, oder die Unterlage war geneigt (nicht geprüft).
- Am 03.12. war die Kalibrierung in allen 30 Messungen ruhig.
- Datenverlust gab es an beiden Tagen nur einmal, jeweils etwa 0,75 s. Die Zeitachse bleibt dabei richtig, in `t_s` ist die Lücke sichtbar.

## 11. Grenzen und Fehlerquellen

- In Bewegung kommt die Lage nur aus dem Gyroskop. Ein Rest-Nullpunktfehler wächst daher linear mit der Zeit im Winkel. Korrigiert wird nur in Ruhephasen.
- Die Position stimmt nur bei Rollen ohne Gleiten. Rutscht der Stein oder wird er angefasst, sind `x_mm` und `y_mm` falsch.
- Der Sensorort ist angenommen (Mitte der Tasche). Er geht nur in die Position ein.
- Die Einbaukorrektur setzt eine waagrechte Unterlage voraus. Die Neigung der Unterlage wurde nicht gemessen.
- Auflösung: 70 m°/s entsprechen 0,0012 rad/s, 0,488 mg entsprechen 0,0048 m/s².

## 12. Literatur und Quellen

1. STMicroelectronics: *LSM6DS3TR-C, iNEMO inertial module: always-on 3D accelerometer and 3D gyroscope.* Datenblatt DocID030071 Rev. 3, 2017. https://www.st.com/resource/en/datasheet/lsm6ds3tr-c.pdf (abgerufen am 03.12.2026). Lokal: `Code-Erklaerung/Datenblatt_LSM6DS3TR-C.pdf`.
2. Seeed Studio: *Getting Started with Seeed Studio XIAO nRF52840 Series.* https://wiki.seeedstudio.com/XIAO_BLE/ (abgerufen am 09.12.2026).
3. A. Garcia, M. Hubbard: *Spin reversal of the rattleback: theory and experiment.* Proc. R. Soc. Lond. A **418**, 165–197 (1988). doi:10.1098/rspa.1988.0078
4. Software: CircuitPython mit `adafruit_ble` (Board), `bleak` (Bluetooth am Mac), numpy, scipy, pandas (Rechnung).

Ausführliche Erklärung des Codes Zeile für Zeile: `Code-Erklaerung/01_board_code.pdf` und `02_messen.pdf`.

## 13. Anhänge an diesem Eintrag

- `Abb1_Blockschaltbild.png`, `Abb2_Stein_Achsen.png`
- `Bauteile.jpeg`, `Sensor.jpeg`
- `Board/code.py`, `messen.py`, `stein.py`, `requirements.txt`
- Beispieldatei `messreihe1_messung01_kiko_20mm.csv`
- Datenblatt `Datenblatt_LSM6DS3TR-C.pdf`
