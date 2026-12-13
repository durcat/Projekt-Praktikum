# Laborbuch: Datenaufnahme für den Wackelstein

**Aufgabe:** Der Wackelstein soll seine Bewegung selbst messen und die Daten kabellos an den Mac schicken. Dort soll pro Versuch eine CSV-Datei entstehen.

---

## 1. Was will ich messen?

Physik dahinter (Garcia & Hubbard [4]): Der Stein dreht sich um die Senkrechte (Spin) und kippt dabei von Spitze zu Spitze bzw. rollt von Seite zu Seite. Über die Kopplung kehrt sich der Spin irgendwann um.

Für die Auswertung brauche ich:
- den Spin über die Zeit, daraus die Umkehrzeit
- Kipp- und Rollwinkel, also die Schwingungen
- wenn möglich die Lage des Steins und seinen Weg auf dem Boden

Direkt messen muss ich dafür nur zwei Dinge: die **Drehrate in 3 Achsen** (Gyroskop) und die **Beschleunigung in 3 Achsen**. Die Beschleunigung brauche ich vor allem, um in Ruhe die Senkrechte zu finden. Alles andere lässt sich daraus berechnen.

Anforderungen:
- **Kein Kabel am Stein**, sonst störe ich die Bewegung. Also Funk.
- **Messtakt:** Die schnellste Bewegung ist das Kippen mit etwa 7 Hz. Ich brauche also deutlich mehr als 14 Hz, für eine saubere Integration eher einige hundert Hz.
- **Zeit jedes Messpunkts genau kennen**, sonst stimmen Umkehrzeit und Winkel nicht.
- Eine Messung dauert bis etwa eine Minute.

## 2. Wie will ich es speichern?

Entscheidungen:
- **Pro Messung eine CSV-Datei**, eine Zeile pro Messpunkt. CSV kann ich mit Python und Excel öffnen.
- **Spalten in SI-Einheiten**, die Einheit steht im Spaltennamen: `t_s`, `ax_m_s2`, `ay_m_s2`, `az_m_s2`, `wx_rad_s`, `wy_rad_s`, `wz_rad_s`, dazu die berechneten Spalten `kipp_grad`, `roll_grad`, `dreh_grad`, `spin_rad_s`, `x_mm`, `y_mm`.
- **Umrechnen erst am Mac.** Das Board schickt nur Rohwerte. Das Board rechnet langsam, und Rohwerte verlieren nichts.
- **Dateiname sagt, welcher Versuch:** `NAME_PERSON_LÄNGEmm.csv`. Die Länge der Eisenstäbe legt fest, welcher Stein es ist.
- **Nie überschreiben:** Gibt es den Namen schon, wird `_2`, `_3` … angehängt.
- Ablage im Ordner `messungen/` neben dem Programm.
- **Notfall:** Stürzt die Umrechnung ab, werden die Rohdaten als `…_roh.csv` gesichert.

## 3. Welche Infos nehme ich zusätzlich mit?

Oben in jede CSV kommen Kopfzeilen mit `#`. pandas überspringt sie mit `comment="#"`.

- `name`, `person`, `eisenstab_mm`, `datum`: welcher Versuch, wer, welcher Stein, wann
- `stand`, `board`: Version von Messprogramm und Board-Code
- `rate_nominal_hz`, `rate_gemessen_hz`: eingestellte und tatsächliche Messrate
- `bereich_g`, `bereich_dps`: Messbereiche, nötig für die Umrechnung
- `messwerte`, `verloren`: Datenqualität
- `kalibrierung_von_s`, `kalibrierung_bis_s`, `kalibrierung_ruhig`, `gyro_offset_rad_s`, `einbau_korrektur_grad`: wie kalibriert wurde
- `akku_v`: Bei leerem Akku bricht der Funk ein, das will ich später erkennen können
- `modell`, `achsen`: welches Steinmodell und welche Achsen gemeint sind

## 4. Was bietet das Board?

Board: Seeed Studio XIAO nRF52840 Sense. Quelle: Seeed-Wiki [2].

- Mikrocontroller **nRF52840**: Arm Cortex-M4, 64 MHz, **Bluetooth LE eingebaut**
- **IMU LSM6DS3TR-C** (6 Achsen) schon auf der Platine, mit eigenem Strom-Pin `IMU_PWR` und eigenem I²C-Bus (`IMU_SCL`, `IMU_SDA`)
- **Ladechip** für einen LiPo, lädt über USB-C. Die Ladeanzeige liegt an `CHARGE_STATUS` (LOW = lädt)
- **Akkuspannung messbar:** Spannungsteiler 1 MΩ / 510 kΩ an `VBATT`, freigeschaltet mit `READ_BATT_ENABLE` = LOW. Warnung im Wiki: nie auf HIGH setzen, solange ein Akku dranhängt.
- Lötpads **BAT+ / BAT−** auf der Rückseite. Unser Akku (3,7 V, 250 mAh) passt.
- Mikrofon, das ich nicht brauche
- Programmierbar mit Arduino oder **CircuitPython**

**Entscheidung: CircuitPython.** Der Code ist eine Datei `code.py` auf dem USB-Laufwerk CIRCUITPY und startet von selbst. Es ist dieselbe Sprache wie am Mac. Nachteil: Python auf dem Board ist langsam. Das muss ich im Auge behalten (siehe Schritt 5 und 6).

## 5. IMU anschauen und Datenblatt lesen

Datenblatt: STMicroelectronics, LSM6DS3TR-C [1], liegt in `Code-Erklaerung/`.

Grob: 3D-Beschleunigung und 3D-Gyroskop, I²C oder SPI, Messrate und Messbereiche einstellbar, eingebauter Zwischenspeicher (FIFO).

**Wichtigste Erkenntnis: der FIFO.** Der Sensor misst selbst in seinem eigenen Takt und legt die Werte in einen 4-KB-Speicher. Ich muss also nicht jeden Messpunkt einzeln im Takt abfragen (das schafft CircuitPython nicht gleichmäßig), sondern hole den Speicher blockweise ab. Die fertige Bibliothek `adafruit_lsm6ds` kann nur Einzelwerte lesen. Also spreche ich die Register direkt an.

Was ich aus dem Datenblatt herausschreibe:

| Was | Wert | Wofür |
|---|---|---|
| I²C-Adresse | 0x6A | IMU ansprechen |
| I²C-Takt | Fast Mode, 400 kHz | Bus so schnell wie möglich |
| WHO_AM_I | Register 0x0F, Antwort 0x6A | prüfen, ob die IMU antwortet |
| CTRL1_XL (0x10) | Bits 7–4 Messrate, Bits 3–2 Messbereich der Beschleunigung | einstellen |
| CTRL2_G (0x11) | dasselbe für das Gyroskop | einstellen |
| Bits Messrate | 104 Hz = 0100, 208 Hz = 0101, 416 Hz = 0110, 833 Hz = 0111 | |
| Bits Bereich Beschleunigung | ±2 g = 00, ±4 g = 10, ±8 g = 11, ±16 g = 01 (Achtung, nicht der Reihe nach) | |
| Bits Bereich Gyroskop | ±250 °/s = 00, ±500 = 01, ±1000 = 10, ±2000 = 11 | |
| CTRL3_C (0x12) | Bit 0 Reset, Bit 2 Adresse zählt beim Lesen weiter, Bit 6 BDU (nie halb alte, halb neue Werte) | Grundeinstellung |
| FIFO_CTRL3 (0x08) | was in den FIFO kommt: Gyroskop und Beschleunigung, jeder Wert | |
| FIFO_CTRL5 (0x0A) | Bits 6–3 FIFO-Rate, Bits 2–0 Modus: 000 = aus (leert ihn), 001 = FIFO-Modus (hält an, wenn voll) | |
| FIFO_STATUS1–4 (0x3A–0x3D) | Anzahl ungelesener Werte, Position im Muster | wie viel ich abholen kann |
| FIFO_DATA_OUT (0x3E) | Ausgang des FIFO | abholen |
| FIFO-Größe | 4 KB = 2048 Werte à 16 Bit, also 341 Messpunkte à 6 Werte | |
| Reihenfolge im FIFO | erst Gyroskop (x, y, z), dann Beschleunigung (x, y, z) | Rohdaten zerlegen |
| Empfindlichkeit | 0,488 mg pro Bit bei ±16 g, 70 m°/s pro Bit bei ±2000 °/s | Umrechnung am Mac |
| Hinweis | nach dem Umschalten in den FIFO-Modus den ersten Wert verwerfen | Anfang sauber machen |

Entscheidungen daraus:
- **Messrate 416 Hz.** Beim Kippen mit 7 Hz sind das rund 60 Punkte pro Schwingung, das reicht gut. 833 Hz ginge auch, aber da bremst der Funk (siehe Schritt 6).
- **Größte Messbereiche, ±16 g und ±2000 °/s.** Andrehen von Hand und Stöße sollen nicht übersteuern. Mit ±250 °/s hat es in einem früheren Versuch übersteuert. Die Auflösung reicht trotzdem: 70 m°/s sind 0,0012 rad/s, 0,488 mg sind 0,0048 m/s².
- **Umrechnung** (N = Rohwert):

$$a = N\cdot 0{,}488\cdot 10^{-3}\cdot 9{,}80665\ \mathrm{m/s^2},\qquad \omega = N\cdot 70\cdot 10^{-3}\cdot\frac{\pi}{180}\ \mathrm{rad/s}$$

- **Datenmenge:** 416 Messpunkte/s × 6 Werte × 2 Byte = 5 kB/s. Der FIFO ist nach 341 / 416 Hz = 0,82 s voll. Ich muss also deutlich öfter als alle 0,8 s abholen.

## 6. Recherche: Wie bekomme ich die Daten per Bluetooth zum Mac?

Fragen: Wie funktioniert Bluetooth LE? Wie viel schafft es? Was gibt es schon fertig?

Gefunden:
- **Grundprinzip:** Das Board ist das „Peripheral“. Es macht Werbung (Advertising) mit einem Namen und einer Dienst-UUID. Der Mac ist das „Central“, er sucht und verbindet sich. Daten laufen über eine „Characteristic“ in einem „Service“: Board → Mac per Notify, Mac → Board per Write.
- **Fertige Lösung `UARTService`** aus `adafruit_ble`: schickt nur 20 Byte pro Funkpaket. Frühere Versuche mit Textwerten kamen damit nur auf etwa 20 Messpunkte pro Sekunde. Viel zu wenig.
- **Besser: `_bleio.PacketBuffer`** aus CircuitPython. Damit wird jedes `write()` ein ganzes Funkpaket in der ausgehandelten Größe. Beim Mac sind das meist 182 Byte Nutzdaten.
- **Binär statt Text:** Als Text braucht ein Messpunkt etwa 48 Byte, roh nur 12 Byte.
- **Verbindungsintervall** = wie oft der Funk aufwacht. Das Board kann es anfragen, der Mac entscheidet. macOS erlaubt meist nur 15 ms, Windows 7,5 ms. Unter Windows liefen 833 Hz in einem früheren Test verlustfrei, am Mac können 833 Hz Lücken bekommen. Deshalb **416 Hz**.
- **Mac-Seite:** Python-Bibliothek `bleak` [3]. Läuft auf macOS und Windows und arbeitet asynchron (asyncio).

Abschätzung: Ein Paket hat 182 Byte. Davon gehen 12 Byte für einen Kopf ab, es bleiben 170 Byte, also 14 Messpunkte pro Paket. Bei 416 Hz sind das etwa 30 Pakete pro Sekunde. Bei 15 ms Intervall gibt es etwa 67 Verbindungsereignisse pro Sekunde. Das passt mit Luft.

**Entscheidung:** eigener Dienst mit eigener UUID und eine einzige Characteristic für beide Richtungen (Notify und Write ohne Antwort), dazu PacketBuffer und binäre Rohdaten.

## 7. Skelett des Board-Codes (`Board/code.py`)

```
Setup:     IMU-Strom an → I²C mit 400 kHz → WHO_AM_I prüfen → Reset → BDU und Adress-Zählung an → FIFO aus
Schleife:
    als „Wackelstein“ werben, auf den Mac warten
    verbunden → Sensor an
    solange verbunden:
        Befehl lesen (START / STOP / AKKU)
        wenn die Messung läuft: FIFO abholen und senden
    Verbindung weg → Sensor aus
```

Warum der Sensor schon beim Verbinden angeht und nicht erst bei START: Direkt nach dem Einschalten wandert der Nullpunkt des Gyroskops noch ein paar Sekunden. So ist er beim Start schon eingeschwungen. Ohne Verbindung schläft der Sensor und braucht nur ein paar µA statt etwa 1 mA.

## 8. Was ich schon festlegen kann

### Ablauf der Verbindung
- Das Board wirbt mit dem Namen `Wackelstein` und der Dienst-UUID `6e57a001-1c4b-4d2e-9f3a-5b8c7d2e1f40`. Die Characteristic hat die UUID `6e57a002-1c4b-4d2e-9f3a-5b8c7d2e1f40`. Beide müssen in `code.py` und `messen.py` gleich sein.
- Der Mac verbindet sich, schaltet Notify ein und schickt Textbefehle: `START`, `STOP`, `AKKU`.
- Das Board antwortet mit Textpaketen.
- Verbindungsintervall: beim Messen 15 ms anfragen (Durchsatz), in den Pausen 100 ms (spart Strom).

### Paketformat (little-endian)

Datenpaket:
```
'D' (1 Byte) | n (1) | idx (4) | t_us (4) | fifo (2) | n × [gx gy gz ax ay az] (je int16)
```
- `n`: Anzahl der Messpunkte in diesem Paket
- `idx`: Nummer des ersten Messpunkts seit START. Fehlen Nummern, sind Werte verloren.
- `t_us`: Board-Uhr in µs, als der Füllstand gelesen wurde
- `fifo`: so viele Messpunkte lagen da im FIFO. Der neueste davon (Nummer idx + fifo − 1) ist also ungefähr zur Zeit t_us entstanden. Damit bestimme ich am Mac die echte Messrate. Der Sensor hat einen eigenen Taktgeber und ist nicht quarzgenau: In einem früheren Test kamen statt 833 Hz tatsächlich 843 Hz heraus.

Textpaket:
```
'T' | Länge | Text
```
Beispiele: `start,version=wackelstein-1,rate=416,g=16,dps=2000,paket=14`, `akku,3.912,0`, `stop,8123`, `luecke,316`, `fehler,…`

### Wie das Senden abläuft
```
FIFO-Füllstand lesen → k ganze Messpunkte
angefangener Messpunkt am Ausgang? → Rest bis zum nächsten Anfang wegwerfen (vor allem direkt nach dem Start)
k ≥ 14 oder 0,1 s vorbei?
    ja   → n Messpunkte in einem I²C-Rutsch direkt hinter den Kopf lesen → Kopf eintragen → write() → idx += n
    nein → schlafen, bis genug Punkte da sind (spart Strom)
FIFO fast voll (ab 1800 Werten) oder 0,25 s nichts gekommen?
    → FIFO neu starten, idx um die verpasste Zeit weiterzählen, „luecke“ melden
alle 10 s: Akkuspannung senden
```
Kleiner Trick: Puffer einmal anlegen und immer wieder benutzen. In CircuitPython kostet jedes neue Objekt Zeit, und der Speicherbereiniger hält das Programm sonst kurz an.

### Wie der Mac speichert und aufteilt
- Eine Funknachricht kann mehrere Pakete enthalten, weil kleine Textpakete an ein Datenpaket angehängt werden. Also jede Nachricht Paket für Paket zerlegen.
- Pro Datenpaket merken: die Nummern idx bis idx + n − 1, die Rohwerte (n × 6) und die Zeitmarke (idx + fifo − 1, t_us).
- Erst bei `end` alles zusammensetzen: Zeitachse → Umrechnung in SI → Kalibrierung → Lage, Winkel und Position (`stein.py`) → CSV.
- Die Zeitachse kommt aus einer Ausgleichsgeraden durch alle Zeitmarken. Die Steigung ist die echte Zeit pro Messpunkt:

$$t_\text{Board} = t_0 + k\cdot\Delta t \quad\Rightarrow\quad f_\text{echt} = \frac{1}{\Delta t}$$

## 9. Code am Mac zum Empfangen (`messen.py`)

- `BleakScanner.find_device_by_filter(…)`: sucht das Board über die Dienst-UUID oder den Namen
- `BleakClient.connect()`, dann `start_notify(KANAL_UUID, callback)`: Der Callback bekommt jede Nachricht und zerlegt sie.
- Befehle schicken: `write_gatt_char(KANAL_UUID, b"START", response=False)`
- Auf Antwort warten: Befehl schicken und auf das passende Textpaket warten (3 s Timeout). So merke ich, wenn das Board nicht antwortet, z. B. weil noch alter Code drauf ist.
- Bricht die Verbindung ab, wird automatisch neu gesucht. Läuft gerade eine Messung, wird gespeichert, was schon da ist.
- Live-Kalibrierung: alle 0,25 s prüfen, ob die letzte Sekunde ruhig war. Dann kommt die Meldung „Kalibriert, jetzt den Stein andrehen“.

## 10. CLI: per Befehl verbinden und das Board immer wieder abfragen

**Problem:** `bleak` arbeitet asynchron. Ein normales `input()` blockiert die ganze Schleife. Während ich tippe, kämen dann keine Pakete an.

**Recherche:** `prompt_toolkit` [3] hat `PromptSession.prompt_async()`. Das wartet asynchron auf die Eingabe, und Bluetooth läuft weiter. Mit `patch_stdout()` zerreißen Statusmeldungen die Eingabezeile nicht.

**Aufbau:**
- Hintergrundaufgabe 1: Verbindung halten (suchen, verbinden, nach Abbruch neu verbinden)
- Hintergrundaufgabe 2: Anzeige (Kalibrierung, dann alle 2 s Spin, Wackeln, Messwerte, verlorene Werte)
- Vordergrund: Eingabezeile `> ` und Befehle ausführen

**Befehle:**
```
-k -csv NAME           Messung starten, Kiko (Eisenstab 20 mm)
-j -LÄNGE -csv NAME    Messung starten, Janosch, z. B. -j -15 -csv messung1
end                    Messung beenden und speichern
abbruch                laufende Messung verwerfen
akku                   Akkustand des Boards
hilfe                  alle Befehle
exit                   Programm beenden
```

Eingaben werden geprüft: Die Person muss angegeben sein, die Stablänge muss plausibel sein (1 bis 60 mm), und der Dateiname darf nur Buchstaben, Ziffern, - und _ enthalten (Umlaute werden ausgeschrieben).

Start per Doppelklick: `messen.command` (Mac) bzw. `messen.bat` (Windows). Die Startdatei prüft die Python-Umgebung und installiert fehlende Pakete aus `requirements.txt`.

**Eingebaut.** Ablauf einer Messung jetzt: `messen.command` starten → `-k -csv messung1` → Stein ruhig liegen lassen, bis „Kalibriert“ kommt → andrehen → `end`.

## Stand und nächste Schritte

- Fertig: `Board/code.py` (Version `wackelstein-1`), `messen.py` und `stein.py`, Stand 26.11.2026, im Ordner `Seeed Studio XIAO nRF52840 Sense/new code/`.
- Nächste Schritte: Testmessungen im Stein (läuft die Kalibrierung? Wie groß ist die echte Messrate? Gehen Werte verloren?), danach die Auswertung (`auswerten.py`).

## Quellen

1. STMicroelectronics: *LSM6DS3TR-C, iNEMO inertial module: always-on 3D accelerometer and 3D gyroscope.* Datenblatt DocID030071 Rev. 3, 2017. https://www.st.com/resource/en/datasheet/lsm6ds3tr-c.pdf
2. Seeed Studio: *Getting Started with Seeed Studio XIAO nRF52840 Series.* https://wiki.seeedstudio.com/XIAO_BLE/
3. Dokumentation der Bibliotheken: CircuitPython `_bleio` und `adafruit_ble` (Board), `bleak` (Bluetooth am Mac), `prompt_toolkit` (Eingabezeile)
4. A. Garcia, M. Hubbard: *Spin reversal of the rattleback: theory and experiment.* Proc. R. Soc. Lond. A **418**, 165–197 (1988)
