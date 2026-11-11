# Der Board-Code im Detail (`code.py`, Firmware v3)

Dieses Dokument erklärt **jede Zeile** von [`code.py`](code.py), der Datei, die auf dem
XIAO nRF52840 Sense läuft. Es richtet sich an jemanden, der Python kann, aber weder
CircuitPython noch Bluetooth Low Energy (BLE) noch den IMU-Chip kennt.

Zeilennummern beziehen sich auf `code.py` in diesem Ordner (Stand: 29.10.2026).

---

## Inhalt

1. [Was der Code tut, in einem Absatz](#1-was-der-code-tut-in-einem-absatz)
2. [Die Hardware, die der Code anspricht](#2-die-hardware-die-der-code-anspricht)
3. [Wie CircuitPython den Code startet](#3-wie-circuitpython-den-code-startet)
4. [Die Idee hinter v3: warum FIFO und Binärpakete](#4-die-idee-hinter-v3-warum-fifo-und-binärpakete)
5. [Durchgang durch den Code, Abschnitt für Abschnitt](#5-durchgang-durch-den-code-abschnitt-für-abschnitt)
6. [Das Übertragungsprotokoll (Byte für Byte)](#6-das-übertragungsprotokoll-byte-für-byte)
7. [Die Register des IMU-Chips](#7-die-register-des-imu-chips)
8. [Die Hauptschleife als Ablaufdiagramm](#8-die-hauptschleife-als-ablaufdiagramm)
9. [Sonderfälle: Überlauf, Verbindungsabbruch, Fehler](#9-sonderfälle-überlauf-verbindungsabbruch-fehler)
10. [Gemessene Leistung](#10-gemessene-leistung)
11. [Bibliotheken auf dem Board](#11-bibliotheken-auf-dem-board)
12. [Grenzen und bekannte Eigenheiten](#12-grenzen-und-bekannte-eigenheiten)
13. [Was sich gegenüber v1/v2 geändert hat](#13-was-sich-gegenüber-v1v2-geändert-hat)
14. [Begriffe](#14-begriffe)

---

## 1. Was der Code tut, in einem Absatz

Das Board schaltet den Bewegungssensor (IMU) ein, stellt ihn so ein, dass er **selbstständig
833-mal pro Sekunde** Beschleunigung und Drehrate misst und die Werte in seinem eigenen
Zwischenspeicher (FIFO) sammelt. Dann wartet das Board, bis sich ein PC per Bluetooth
verbindet und den Startbefehl schickt. Ab da holt es den Zwischenspeicher immer wieder
in einem Rutsch ab und schickt die **rohen 16-Bit-Messwerte** in großen Bluetooth-Paketen
an den PC, jedes Paket mit Nummerierung und Zeitstempel, damit der PC jede einzelne
Messung zeitlich exakt einordnen und verlorene Pakete erkennen kann. Nebenbei meldet es
alle 10 s die Akkuspannung.

---

## 2. Die Hardware, die der Code anspricht

| Bauteil | Was es ist | Wie der Code es erreicht |
|---|---|---|
| **nRF52840** | Der Mikrocontroller (64 MHz Arm Cortex-M4) mit eingebautem Bluetooth-Funk | läuft CircuitPython, BLE über `_bleio` / `adafruit_ble` |
| **LSM6DS3TR-C** | 6-Achsen-IMU von ST: 3 Achsen Beschleunigung + 3 Achsen Drehrate (Gyroskop) | I²C-Bus, Adresse `0x6A` |
| **IMU-Stromversorgung** | Die IMU hängt an einem eigenen Schaltpin, ist also zunächst aus | Pin `IMU_PWR` (P1.08) |
| **I²C-Leitungen der IMU** | Takt- und Datenleitung nur für die IMU | `IMU_SCL` (P0.27), `IMU_SDA` (P0.07) |
| **Akku-Messung** | Spannungsteiler 1 MΩ / 510 kΩ vom Akku auf einen Analog-Pin | `VBATT` (P0.31), freigeschaltet über `READ_BATT_ENABLE` (P0.14) |
| **Lade-IC BQ25101** | Lädt den Akku über USB, meldet "lädt gerade" | `CHARGE_STATUS` (P0.17), LOW = lädt |

Die Pin-Namen (`board.IMU_PWR` usw.) sind in CircuitPython für dieses Board fest
definiert, man muss die P-Nummern nicht selbst kennen.

---

## 3. Wie CircuitPython den Code startet

- CircuitPython ist eine Python-Variante für Mikrocontroller. Das Board erscheint am PC als
  USB-Laufwerk **CIRCUITPY**. Liegt dort eine Datei `code.py`, wird sie nach dem Einschalten
  (und nach jedem Speichern auf das Laufwerk) **automatisch ausgeführt**.
- Es gibt kein Betriebssystem und keine Threads. Der Code ist ein einziges Programm, das
  von oben nach unten läuft und dann in einer Endlosschleife (`while True`, Zeile 209)
  bleibt.
- Bluetooth läuft im Hintergrund in einem eigenen Funk-Stack von Nordic ("SoftDevice"),
  der per Interrupt arbeitet. Der Python-Code übergibt ihm nur Daten. Funkverkehr passiert
  also auch, während Python gerade etwas anderes tut.
- `print()`-Ausgaben und Fehlermeldungen erscheinen auf der seriellen USB-Konsole
  (unter Windows z. B. `COM4`, 115200 Baud).

---

## 4. Die Idee hinter v3: warum FIFO und Binärpakete

Die alte Version (v2) machte 20-mal pro Sekunde: Sensor abfragen → Werte als Text
formatieren (`"12,345,0.12,..."`) → Text in 20-Byte-Stücken verschicken → 50 ms warten.
Das hat drei harte Grenzen:

1. **Python ist langsam.** Jede einzelne Abfrage über die Adafruit-Bibliothek kostet
   Millisekunden. Mehr als ein paar hundert Abfragen pro Sekunde schafft CircuitPython nicht,
   und der Takt schwankt mit jeder Verzögerung im Code.
2. **Text ist verschwenderisch.** Ein Messpunkt brauchte als Text ~48 Byte, als rohe Zahlen
   nur 12 Byte (6 Werte × 2 Byte).
3. **20-Byte-Pakete.** Die Bibliothek schickte immer nur 20 Byte pro Funkpaket.

v3 dreht das um:

- **Der Sensor misst selbst.** Der LSM6DS3TR-C hat einen eingebauten Taktgeber und einen
  4-KB-Speicher (FIFO = "first in, first out", eine Warteschlange). Einmal eingestellt,
  misst er in absolut gleichmäßigem Takt und legt jeden Messdatensatz hinten in die
  Schlange. Python muss nicht mehr im Takt sein, es muss die Schlange nur oft genug leeren.
- **Auslesen im Block.** Statt 6 Einzelabfragen pro Messpunkt liest das Board bis zu
  41 Messpunkte (492 Byte) in **einer** I²C-Übertragung.
- **Rohdaten binär.** Die 16-Bit-Zahlen aus dem Sensor gehen unverändert raus. Keine
  Rundung, kein Text. Umgerechnet in m/s² und rad/s wird erst am PC.
- **Große Funkpakete.** Statt 20 Byte bis zu 509 Byte pro Paket, und die Verbindung wird
  auf das schnellstmögliche Intervall (7,5 ms) gestellt.

---

## 5. Durchgang durch den Code, Abschnitt für Abschnitt

### 5.1 Kopfkommentar (Zeilen 1–17)

Fasst Zweck und Protokoll zusammen. Das Protokoll ist in [Kapitel 6](#6-das-übertragungsprotokoll-byte-für-byte)
ausführlich beschrieben.

### 5.2 Imports (Zeilen 18–24)

```python
import time, struct, board, digitalio, busio, analogio, _bleio
```

| Modul | Wofür |
|---|---|
| `time` | Warten (`sleep`) und Zeit messen (`monotonic_ns`, Nanosekunden seit dem Start) |
| `struct` | Zahlen in Bytes packen (`pack_into`) für die Binärpakete |
| `board` | Pin-Namen dieses Boards (`board.IMU_PWR` ...) |
| `digitalio` | Digitale Pins schalten/lesen (IMU-Strom, Akku-Freigabe, Ladeanzeige) |
| `busio` | I²C-Bus zur IMU |
| `analogio` | Analogwert lesen (Akkuspannung) |
| `_bleio` | Die Bluetooth-Schnittstelle von CircuitPython direkt. Gebraucht für `PacketBuffer` |

Aus der Bibliothek `adafruit_ble` (liegt in `CIRCUITPY/lib`):

| Import | Wofür |
|---|---|
| `BLERadio` | Das Funkmodul: Name setzen, werben (advertising), Verbindungen abfragen |
| `ProvideServicesAdvertisement` | Werbepaket, das dem PC sagt "ich biete diesen Dienst an" |
| `Attribute` | Zugriffsrechte für Characteristics (`OPEN` = ohne Kopplung/Verschlüsselung) |
| `Characteristic`, `ComplexCharacteristic` | Bausteine eines BLE-Dienstes (siehe 5.8) |
| `Service` | Basisklasse für einen eigenen BLE-Dienst |
| `VendorUUID` | Eigene 128-Bit-Kennung für Dienst und Characteristic |

Die IMU-Bibliothek `adafruit_lsm6ds` wird **nicht mehr** importiert. Sie kann nur einzelne
Werte abfragen, kein Burst-Lesen des FIFO. Deshalb spricht v3 die Register direkt an.

### 5.3 Konstanten für den Sensor (Zeilen 26–34)

```python
FIRMWARE = "v3"
ADR = 0x6A
WHO_AM_I, CTRL1_XL, CTRL2_G, CTRL3_C = 0x0F, 0x10, 0x11, 0x12
FIFO_CTRL3, FIFO_CTRL5, FIFO_STATUS1, FIFO_DATA = 0x08, 0x0A, 0x3A, 0x3E
ODR_CODE = {12: 1, 26: 2, 52: 3, 104: 4, 208: 5, 416: 6, 833: 7, 1666: 8}
ACC_CODE = {2: 0, 4: 2, 8: 3, 16: 1}
GYRO_CODE = {250: 0, 500: 1, 1000: 2, 2000: 3}
```

- `FIRMWARE` wird beim Start an den PC gemeldet, damit man in jeder CSV sieht, welche
  Version gemessen hat.
- `ADR = 0x6A`: Die I²C-Adresse der IMU auf diesem Board.
- Die Registeradressen sind Speicherstellen im Chip, über die man ihn konfiguriert bzw.
  ausliest. Was jedes Register bedeutet, steht in [Kapitel 7](#7-die-register-des-imu-chips).
- `ODR_CODE`: ODR = Output Data Rate = Messrate. Der Chip will nicht "833", sondern einen
  4-Bit-Code (`7` = 833 Hz). Das Wörterbuch übersetzt.
- `ACC_CODE`: Messbereich der Beschleunigung in ±g → 2-Bit-Code. Die Reihenfolge ist im
  Chip tatsächlich so ungewöhnlich (`16 g` = `01`), siehe Datenblatt.
- `GYRO_CODE`: Messbereich des Gyros in ±°/s → 2-Bit-Code.

### 5.4 IMU einschalten (Zeilen 36–39)

```python
imu_pwr = digitalio.DigitalInOut(board.IMU_PWR)
imu_pwr.direction = digitalio.Direction.OUTPUT
imu_pwr.value = True
time.sleep(0.1)
```

Auf dem XIAO Sense ist die IMU über einen eigenen Pin mit Strom versorgt (spart Strom,
wenn man sie nicht braucht). Pin als Ausgang, auf HIGH → IMU hat Strom. Die 100 ms
Wartezeit gibt dem Chip Zeit zum Hochfahren (laut Datenblatt braucht er einige ms).

### 5.5 I²C-Bus öffnen und dauerhaft sperren (Zeilen 41–45)

```python
i2c = busio.I2C(board.IMU_SCL, board.IMU_SDA, frequency=400000)
while not i2c.try_lock():
    pass
_w = bytearray(2)
_r = bytearray(4)
```

- **I²C** ist ein serieller Bus mit zwei Leitungen. `frequency=400000` stellt 400 kHz ein
  ("Fast Mode"), das Maximum dieses Chips über I²C. Standard wäre 100 kHz, das wäre für
  833 Hz zu knapp. Gemessen: 492 Byte lesen dauert 11,25 ms.
- **`try_lock()`**: In CircuitPython muss man den Bus "sperren", bevor man direkt darauf
  zugreift (damit sich nicht zwei Programmteile in die Quere kommen). Normalerweise sperrt
  und entsperrt man für jeden Zugriff. Hier gibt es nur einen Benutzer, deshalb wird
  **einmal für immer** gesperrt. Das spart bei jedem der ~1000 Zugriffe pro Sekunde Zeit.
- `_w` und `_r` sind wiederverwendete Puffer. In CircuitPython kostet jedes Anlegen neuer
  Objekte Zeit und kann den Speicherbereiniger (Garbage Collector) auslösen, der das
  Programm kurz anhält. Deshalb werden häufig gebrauchte Puffer einmal angelegt.

### 5.6 Hilfsfunktionen für Register (Zeilen 48–65)

```python
def schreibe(reg, wert):
    _w[0], _w[1] = reg, wert
    i2c.writeto(ADR, _w)
```

Ein Register beschreiben = zwei Bytes an die IMU schicken: erst die Registeradresse,
dann den neuen Wert.

```python
def lese(reg, n):
    i2c.writeto_then_readfrom(ADR, bytes((reg,)), _r, in_end=n)
    return _r
```

Register lesen = Adresse schicken, dann `n` Bytes zurücklesen. `writeto_then_readfrom`
macht beides in einer Übertragung ("Repeated Start"). Wird nur für seltene Zugriffe
benutzt (WHO_AM_I).

```python
_status_reg = bytes((FIFO_STATUS1,))

def fifo_status():
    i2c.writeto_then_readfrom(ADR, _status_reg, _r)
    s = _r
    return ((s[1] & 0x07) << 8) | s[0], s[1] & 0x60, ((s[3] & 0x03) << 8) | s[2]
```

Liest die vier FIFO-Statusregister `0x3A`–`0x3D` in einem Zugriff (dank automatischem
Weiterzählen der Adresse, siehe `IF_INC` in Kapitel 7). Liefert drei Werte:

| Rückgabe | Herkunft | Bedeutung |
|---|---|---|
| **Wörter im FIFO** | 11 Bit: untere 8 aus `s[0]`, obere 3 aus `s[1] & 0x07` | Wie viele 16-Bit-Werte gerade im FIFO liegen (0–2047). Ein Datensatz (gx, gy, gz, ax, ay, az) = 6 Wörter |
| **voll/übergelaufen** | `s[1] & 0x60` = Bits `OVER_RUN` (0x40) und `FIFO_FULL_SMART` (0x20) | ≠ 0, wenn der FIFO voll ist |
| **Muster-Position** | 10 Bit aus `s[2]`, `s[3]` | Welcher der 6 Werte als nächstes kommt (0 = gx, 1 = gy, … 5 = az). Muss 0 sein, sonst wäre man mitten in einem Datensatz |

Diese Funktion wird ~1000-mal pro Sekunde aufgerufen (je 0,27 ms), deshalb ist auch die
Registeradresse vorab als `bytes` angelegt.

### 5.7 Sensor konfigurieren (Zeilen 68–82)

```python
def sensor_start(odr, g, dps):
    schreibe(CTRL3_C, 0x01)  # Software-Reset
    time.sleep(0.05)
    schreibe(CTRL3_C, 0x44)  # BDU + Adresse automatisch weiterzählen
    schreibe(CTRL1_XL, (ODR_CODE[odr] << 4) | (ACC_CODE[g] << 2))
    schreibe(CTRL2_G, (ODR_CODE[odr] << 4) | (GYRO_CODE[dps] << 2))
    schreibe(FIFO_CTRL3, 0x09)
    fifo_neu(odr)
```

Schritt für Schritt:

1. **Software-Reset** (`CTRL3_C = 0x01`): setzt alle Register auf Werkszustand, damit
   keine Reste einer früheren Messung stören. 50 ms warten, bis der Reset durch ist.
2. **`CTRL3_C = 0x44`** = Bit 6 (`BDU`) + Bit 2 (`IF_INC`):
   - `BDU` (Block Data Update): Ein 16-Bit-Wert besteht aus zwei Bytes. BDU verhindert,
     dass man das untere Byte einer alten und das obere Byte einer neuen Messung erwischt.
   - `IF_INC`: Beim Lesen mehrerer Bytes zählt der Chip die Registeradresse selbst weiter.
     Für den FIFO gilt eine Besonderheit: nach dem Ausgaberegister `0x3F` springt die
     Adresse zurück auf `0x3E`. So kann man den FIFO in einem Stück auslesen (am Board
     nachgemessen: 24 Byte Burst = 12 Wörter aus dem FIFO entnommen).
3. **`CTRL1_XL`** (Beschleunigung): obere 4 Bit = Messrate, Bits 3–2 = Messbereich.
   Beispiel 833 Hz, ±16 g: `(7 << 4) | (1 << 2)` = `0x74`.
4. **`CTRL2_G`** (Gyro): gleich aufgebaut. 833 Hz, ±2000 °/s: `(7 << 4) | (3 << 2)` = `0x7C`.
5. **`FIFO_CTRL3 = 0x09`** = `0b001_001`: Gyro (Bits 5–3) und Beschleunigung (Bits 2–0)
   werden beide **ohne Ausdünnung** (Faktor 1) in den FIFO geschrieben. Bei gleicher Rate
   ergibt das pro Messzeitpunkt genau einen Datensatz `gx gy gz ax ay az`.

```python
def fifo_neu(odr):
    schreibe(FIFO_CTRL5, 0)
    schreibe(FIFO_CTRL5, (ODR_CODE[odr] << 3) | 0b001)
```

- `FIFO_CTRL5 = 0` → **Bypass-Modus**: FIFO aus, Inhalt wird verworfen. Das ist der
  offizielle Weg, ihn zu leeren.
- Dann **FIFO-Modus** (`0b001`) mit der FIFO-Rate in Bits 6–3. Wichtig ist die Wahl des
  Modus:
  - *Continuous-Modus* (`0b110`) würde bei vollem Speicher die ältesten Werte
    überschreiben. Wenn das während des Auslesens passiert, verschiebt sich der
    Lesezeiger mitten in einen Datensatz, und plötzlich liest man Gyro-Werte als
    Beschleunigung. Das ist in einer frühen v3-Version am Board tatsächlich passiert
    (Rauschen 1 m/s² statt 0,025).
  - *FIFO-Modus* (`0b001`) hält bei vollem Speicher einfach an. Alles, was drin ist,
    bleibt gültig. Es fehlen dann nur die Messungen danach, und diese Lücke wird sauber
    behandelt (Kapitel 9).

### 5.8 Selbsttest (Zeilen 85–101)

```python
if lese(WHO_AM_I, 1)[0] != 0x6A:
    raise RuntimeError("IMU antwortet nicht (WHO_AM_I falsch)")
```

Jeder Chip dieser Familie hat ein Register mit einer festen Kennung. Steht dort nicht
`0x6A`, ist die IMU nicht erreichbar (kein Strom, falscher Bus) und das Programm bricht
mit einer klaren Meldung auf der USB-Konsole ab.

```python
def fifo_burst_test():
    sensor_start(104, 16, 2000)
    time.sleep(0.15)
    vorher = fifo_status()[0]
    i2c.writeto_then_readfrom(ADR, bytes((FIFO_DATA,)), bytearray(48))
    nachher = fifo_status()[0]
    schreibe(CTRL1_XL, 0)
    schreibe(CTRL2_G, 0)
    return vorher - nachher >= 12
FIFO_BURST_OK = fifo_burst_test()
```

Prüft beim Einschalten, ob das Block-Auslesen funktioniert: 150 ms bei 104 Hz messen
lassen (~15 Datensätze = 90 Wörter), dann 48 Byte = 24 Wörter am Stück lesen. Springt die
Adresse wie gewünscht zurück, sind danach ~24 Wörter weniger im FIFO (abzüglich der paar,
die währenddessen neu dazukamen, deshalb die Schwelle 12). Würde die Adresse
weiterlaufen, wäre nur 1 Wort entnommen. Danach werden beide Sensoren wieder
ausgeschaltet (`ODR = 0`), damit sie bis zum Messstart keinen Strom ziehen.
Das Ergebnis (`fifo_burst=True`) wird bei jedem Messstart an den PC gemeldet.

### 5.9 Akku (Zeilen 106–118)

```python
batt_en = digitalio.DigitalInOut(board.READ_BATT_ENABLE)
batt_en.direction = digitalio.Direction.OUTPUT
batt_en.value = False
vbatt = analogio.AnalogIn(board.VBATT)
laden = digitalio.DigitalInOut(board.CHARGE_STATUS)
laden.pull = digitalio.Pull.UP
AKKU_ALLE_NS = 10000000000
```

- Der Spannungsteiler zum Akku wird über `READ_BATT_ENABLE` (P0.14) freigeschaltet. Der Pin
  wird **dauerhaft auf LOW** gesetzt. Laut Seeed-Wiki darf er nie HIGH sein, solange ein
  Akku dranhängt, sonst kann am Analogpin eine zu hohe Spannung anliegen.
- `vbatt` liest den Analogpin P0.31.
- `laden` liest den Ladestatus des Lade-ICs. Der IC zieht die Leitung beim Laden auf LOW,
  sonst ist sie offen. Der interne Pull-up macht daraus ein sauberes HIGH.
- `AKKU_ALLE_NS`: 10 s in Nanosekunden.

```python
def akku_text():
    roh = sum(vbatt.value for _ in range(16)) / 16
    spannung = roh / 65535 * vbatt.reference_voltage * 1510 / 510
    return f"akku,{spannung:.3f},{0 if laden.value else 1}"
```

- 16 Messungen mitteln glättet das Rauschen des Wandlers.
- `vbatt.value` liegt immer zwischen 0 und 65535 (CircuitPython skaliert auf 16 Bit),
  `reference_voltage` ist die Spannung, die 65535 entspricht (3,3 V).
- `× 1510 / 510`: Der Teiler aus 1 MΩ und 510 kΩ teilt die Akkuspannung durch
  (1000 + 510) / 510 ≈ 2,96. Das wird hier rückgängig gemacht.
- Ergebnis z. B. `"akku,3.912,0"` = 3,912 V, lädt nicht. Prozent rechnet erst der PC aus
  (Kennlinie in `ble_empfang.py`).

### 5.10 Der Bluetooth-Dienst (Zeilen 122–153)

**Hintergrund BLE in drei Sätzen:** Ein BLE-Gerät bietet *Dienste* (Services) an, jeder
Dienst hat *Characteristics* (Datenfelder). Der PC kann eine Characteristic *beschreiben*
(Befehle) oder sie *abonnieren* (Notify): dann schickt das Board neue Daten von sich aus,
ohne dass der PC fragt. Dienste und Characteristics werden über UUIDs (128-Bit-Kennungen)
identifiziert.

```python
class Kanal(ComplexCharacteristic):
    def __init__(self):
        super().__init__(uuid=VendorUUID("5a1b0002-8f2e-4c3d-9a7b-1c2d3e4f5a6b"),
                         properties=Characteristic.NOTIFY | Characteristic.WRITE_NO_RESPONSE,
                         read_perm=Attribute.OPEN, write_perm=Attribute.OPEN, max_length=512)

    def bind(self, service):
        return _bleio.PacketBuffer(super().bind(service), buffer_size=4, max_packet_size=512)
```

- **Eine einzige Characteristic für beide Richtungen**: `NOTIFY` (Board → PC, Messdaten)
  und `WRITE_NO_RESPONSE` (PC → Board, Befehle ohne Bestätigung).
- `max_length=512`: so viel darf ein Wert maximal lang sein (BLE-Obergrenze).
- **`ComplexCharacteristic` statt `Characteristic`**: Nur diese Klasse ruft beim ersten
  Zugriff `bind()` auf und ersetzt sich dann durch das, was `bind()` zurückgibt. So wird aus
  der Characteristic ein **`PacketBuffer`**.
- **`PacketBuffer`** ist CircuitPythons schnellster Weg für BLE-Daten:
  - `write(daten)` schickt `daten` als eine Notification (bis zur ausgehandelten Paketgröße).
  - Er hat zwei Sendepuffer: einer ist gerade beim Funk-Stack, im zweiten sammelt sich das
    nächste Paket. Ist beides belegt, wartet `write()`, bis der Funk ein Paket los ist.
    Das ist die natürliche Bremse: Das Board kann nie schneller senden, als der Funk schafft.
  - **Wichtige Eigenheit:** Passt ein kleines `write()` noch in den zweiten Puffer, wird es
    **an das dort wartende Paket angehängt**. Eine Notification kann also mehrere Pakete
    des Protokolls enthalten (z. B. Datenpaket + Akku-Text). Der PC zerlegt das wieder
    (`imu_stream.zerlege`). Deshalb hat jedes Paket einen Kopf mit Längenangabe.
  - `readinto(puffer)` holt einen empfangenen Befehl ab (gibt 0 zurück, wenn keiner da ist,
    blockiert also nicht). `buffer_size=4`: bis zu 4 Befehle werden gepuffert.

```python
class ImuService(Service):
    uuid = VendorUUID("5a1b0001-8f2e-4c3d-9a7b-1c2d3e4f5a6b")
    kanal = Kanal()
```

Der Dienst mit eigener UUID (`…0001…`) und der einen Characteristic (`…0002…`). Die UUIDs
sind frei erfunden, sie müssen nur auf Board und PC gleich sein (`imu_stream.py`).

```python
ble = BLERadio()
ble.name = "XIAO-IMU"
dienst = ImuService()
kanal = dienst.kanal
adv = ProvideServicesAdvertisement(dienst)
```

- `ble.name`: unter diesem Namen findet der PC das Board (`BleakScanner.find_device_by_name`).
- `dienst.kanal`: der erste Zugriff löst `bind()` aus, ab jetzt ist `kanal` der PacketBuffer.
- `adv`: das Werbepaket, das das Board aussendet, solange niemand verbunden ist.

```python
KOPF = struct.calcsize("<BBHIIH")   # = 14
paket = bytearray(512)
befehl = bytearray(512)
fifo_ziel = bytes((FIFO_DATA,))
_wegwerf = bytearray(12)
```

- `KOPF`: Länge des Datenpaket-Kopfs (Kapitel 6).
- `paket`: **ein** Puffer für alle Datenpakete. Der FIFO wird direkt hinter den Kopf in
  diesen Puffer gelesen, kein Umkopieren.
- `befehl`: Empfangspuffer für Befehle.
- `fifo_ziel`: die Registeradresse `0x3E` als fertiges Byte-Objekt.
- `_wegwerf`: Ablage für angefangene Datensätze, die verworfen werden.

### 5.11 Kleine Helfer (Zeilen 156–186)

```python
def sende_text(text):
    roh = text.encode()[:250]
    kanal.write(struct.pack("<BB", 0x54, len(roh)) + roh)
```

Textmeldung als Paket: Byte `0x54` (= `'T'`), ein Längenbyte, dann der Text (max. 250 Byte,
damit die Länge in ein Byte passt).

```python
def lies_befehl():
    n = kanal.readinto(befehl)
    return bytes(befehl[:n]).decode() if n else ""
```

Liefert den nächsten Befehl als Text oder `""`.

```python
def schnelles_intervall():
    verbindung = ble.connections[0]
    for _ in range(3):
        try:
            verbindung.connection_interval = 7.5
        except Exception:
            return verbindung.connection_interval
        for _ in range(20):
            if verbindung.connection_interval <= 7.5:
                return verbindung.connection_interval
            time.sleep(0.05)
    return verbindung.connection_interval
```

**Das ist die wichtigste Einzeloptimierung.** Eine BLE-Verbindung tauscht nur zu festen
Zeitpunkten Daten aus, dem *Verbindungsintervall*. Windows wählte von sich aus 30 ms.
Gemessen am Board:

| Intervall | Durchsatz (509-Byte-Pakete) |
|---|---|
| 30 ms | 7,0 kB/s |
| 7,5 ms | 18,7 kB/s |

Die Funktion bittet den PC um 7,5 ms (das BLE-Minimum) und wartet bis zu 1 s, ob er
zustimmt, mit bis zu 3 Versuchen. Sie wird **erst beim Messstart** aufgerufen, nicht direkt
nach dem Verbinden. Am Board beobachtet: Eine Anfrage direkt nach dem Verbinden wird vom
CircuitPython-eigenen Verbindungsaufbau (der 15 ms anfragt) überschrieben.

```python
def paketgroesse():
    platz = min(kanal.outgoing_packet_length, len(paket))
    return platz, (platz - KOPF) // 12
```

`outgoing_packet_length` = wie groß eine Notification bei dieser Verbindung sein darf
(MTU − 3). Windows handelt MTU 512 aus → 509 Byte. Abzüglich 14 Byte Kopf passen
(509 − 14) // 12 = **41 Datensätze** in ein Paket. Ein Mac handelt evtl. weniger aus, dann
passen entsprechend weniger hinein. Das passt sich automatisch an.

### 5.12 Messzustand (Zeilen 189–195)

```python
odr, idx, laeuft, gestartet = 833, 0, False, False
idx_neu, t_neu_ns = -1, 0
t_letzt_ns = t_daten_ns = 0
stau = False
```

Diese Variablen stehen **außerhalb** der Verbindungsschleife und überleben deshalb einen
Verbindungsabbruch:

| Variable | Bedeutung |
|---|---|
| `odr` | aktuelle Messrate in Hz |
| `idx` | **Nummer der ältesten Messung, die gerade im FIFO liegt.** Die erste Messung nach dem Start hat Nummer 0. Jedes Datenpaket trägt die Nummer seiner ersten Messung. Daran erkennt der PC Lücken und berechnet die Zeit (`t = idx / Rate`) |
| `laeuft` | wird gerade gemessen und gesendet? |
| `gestartet` | gab es seit dem Einschalten schon einen Startbefehl? (für `W`) |
| `idx_neu`, `t_neu_ns` | Nummer der **neuesten** bekannten Messung und wann sie gesehen wurde. Daraus wird nach einer Lücke weitergezählt |
| `t_letzt_ns` | wann zuletzt ein Paket gesendet wurde (für die 20-ms-Regel) |
| `t_daten_ns` | wann zuletzt mindestens ein Datensatz im FIFO lag (für den Wächter) |
| `stau` | der FIFO ist vollgelaufen und wird gerade leergelesen |

### 5.13 Nach einer Lücke weiterzählen (Zeilen 198–206)

```python
def nach_luecke():
    global idx, idx_neu, t_neu_ns, t_daten_ns, stau
    fifo_neu(odr)
    jetzt = time.monotonic_ns()
    luecke = max(0, idx_neu + 1 + int((jetzt - t_neu_ns) * odr / 1e9) - idx)
    idx += luecke
    idx_neu, t_neu_ns, t_daten_ns, stau = idx - 1, jetzt, jetzt, False
    return luecke
```

Wird aufgerufen, wenn Messungen unwiederbringlich fehlen (FIFO war voll, Verbindung war weg).
Der FIFO wird neu gestartet, und die Nummerierung springt so weit vor, wie in der
Zwischenzeit Messungen entstanden **wären**:

- Die neueste bekannte Messung war `idx_neu` zum Zeitpunkt `t_neu_ns`.
- Seitdem sind `(jetzt − t_neu_ns) × odr` Messzeitpunkte vergangen.
- Die nächste Messung bekommt also ungefähr die Nummer `idx_neu + 1 + vergangene`.
- `luecke` = um wie viel `idx` springt (= Anzahl verlorener Messungen).

Damit bleibt die Zeitachse am PC richtig, auch über Lücken hinweg. Die Abschätzung nutzt
die *Nennrate*. Der Sensor läuft real ~1 % schneller (843 statt 833 Hz), bei einer
Lücke von 1 s ist die Nummer also um etwa 10 Messungen (12 ms) ungenau. Das ist vernachlässigbar.

### 5.14 Die Hauptschleife (Zeilen 209–289)

#### Werben und warten (209–216)

```python
while True:
    ble.start_advertising(adv)
    while not ble.connected:
        pass
    ble.stop_advertising()
    laeuft = False
    akku_zuletzt = 0
    seq = 0
```

Das Board sendet Werbepakete, bis sich ein PC verbindet, und hört dann auf zu werben
(es kann nur eine Verbindung). Nach jeder neuen Verbindung ist erst einmal Pause
(`laeuft = False`), bis ein Befehl kommt. `seq` (Paketzähler) beginnt pro Verbindung bei 0.

#### Befehle auswerten (219–247)

Bei jedem Schleifendurchlauf wird zuerst geprüft, ob der PC etwas geschickt hat:

**`S,<rate>,<g>,<dps>`, neue Messung starten** (220–231):
1. Rate merken, Verbindungsintervall auf 7,5 ms drücken.
2. Sensor mit Rate und Messbereichen konfigurieren (`sensor_start`).
3. Nummerierung auf 0, Zustand zurücksetzen.
4. Paketgröße für diese Verbindung ermitteln.
5. Startmeldung an den PC, z. B.
   `start,v3,odr=833,g=16,dps=2000,paket=509,proben=41,intervall=7.5,fifo_burst=True`.
   Der PC schreibt diese Zeile als Kommentar in die CSV.
6. `akku_zuletzt = 0` → gleich im nächsten Durchlauf wird die Akkuspannung gemeldet.

**`W`, nach Verbindungsabbruch weitermachen** (232–242):
- War seit dem Einschalten nie ein `S` (Board wurde zwischendurch neu gestartet, z. B. Akku
  leer), antwortet das Board `nicht_gestartet`. Der PC schickt dann ein neues `S` und
  verschiebt die Nummerierung selbst.
- Sonst: Intervall wieder auf 7,5 ms, `nach_luecke()` zählt die Nummer um die Funkstille
  weiter, Messung läuft, Meldung `weiter,...,luecke=3202`.

**`X`, anhalten** (243–244): Sendet nichts mehr. Der Sensor misst weiter in den FIFO, der
dann vollläuft und anhält. Bei `W` wird er ohnehin neu gestartet.

Wenn nicht gemessen wird: 5 ms schlafen und von vorn (245–247). Das Schlafen gibt dem
Funk-Stack Luft und spart Strom.

#### Akku melden (249–251)

Alle 10 s eine `akku,...`-Textmeldung.

#### FIFO-Zustand lesen und Stau erkennen (253–266)

```python
t_ns = time.monotonic_ns()
woerter, voll, muster = fifo_status()
if woerter >= 6:
    t_daten_ns = t_ns
elif t_ns - t_daten_ns > 50000000 + 2000000000 // odr:
    voll = True
if voll or woerter >= 2040:
    stau = True
if stau and woerter < 6:
    sende_text(f"ueberlauf,{nach_luecke()}")
    continue
```

- **Zeit zuerst**, dann der Status: `t_ns` ist der Zeitpunkt, zu dem `woerter` Wörter im FIFO
  lagen. Das ist der Zeitstempel fürs Paket.
- **Wächter:** Normalerweise kommt alle 1/odr Sekunden ein neuer Datensatz. Liegt länger als
  50 ms + 2 Messperioden kein vollständiger Datensatz im FIFO, hat er angehalten. Nötig, weil
  das Voll-Flag am Board nicht zuverlässig ankam: Ohne Wächter hat das Board einmal ewig auf
  Daten gewartet, die nie kamen.
- **Stau:** voll (Flag, Wächter oder ≥ 2040 von 2048 Wörtern) → `stau = True`. Ab jetzt wird
  nur noch leergelesen, so schnell es geht.
- **Stau leergelesen** (< 6 Wörter übrig): 4096 Byte = 2048 Wörter sind keine ganze Zahl
  von 6-Wort-Datensätzen, es bleiben immer 2 Wörter Rest. Dann: FIFO neu starten, Lücke
  weiterzählen, `ueberlauf,<anzahl>` an den PC melden.

#### Ausrichtung prüfen (267–272)

```python
if muster:
    if woerter >= 6 - muster:
        i2c.writeto_then_readfrom(ADR, fifo_ziel, _wegwerf, in_end=(6 - muster) * 2)
    else:
        time.sleep(0.001)
    continue
```

Die Daten müssen immer am Anfang eines Datensatzes (`gx`) gelesen werden, sonst wären alle
Werte vertauscht. Steht das Muster nicht auf 0, wird der Rest des angefangenen Datensatzes
weggelesen. Sind dafür noch nicht genug Wörter da (Sensor misst gerade erst), kurz warten.
Im Normalbetrieb kommt das nie vor, weil immer ganze Datensätze gelesen werden.

#### Warten oder senden? (273–279)

```python
lvl = woerter // 6
if not stau and lvl:
    idx_neu, t_neu_ns = idx + lvl - 1, t_ns
if not stau and lvl < pro_paket and (lvl == 0 or t_ns - t_letzt_ns < 20000000):
    time.sleep(0.001)
    continue
```

- `lvl` = ganze Datensätze im FIFO.
- Die neueste Messung hat die Nummer `idx + lvl − 1` und lag zum Zeitpunkt `t_ns` vor.
  Das merkt sich das Board für `nach_luecke()`.
- **Sende-Regel:** Gesendet wird, wenn ein volles Paket (41 Datensätze) zusammen ist
  **oder** seit dem letzten Paket 20 ms vergangen sind. Volle Pakete sparen Funk-Overhead,
  die 20-ms-Grenze hält die Verzögerung klein (wichtig für die Live-Ansicht). Bei 833 Hz
  sind nach 20 ms ~17 Datensätze da. Meist geht also alle ~20–30 ms ein Paket mit ~25
  Datensätzen raus (gemessen: 34 Pakete/s, 24,5 Datensätze/Paket).
- Sonst 1 ms schlafen. Das lässt dem Funk-Stack Rechenzeit.

#### Lesen und senden (280–289)

```python
n = min(lvl, pro_paket)
ende = KOPF + n * 12
i2c.writeto_then_readfrom(ADR, fifo_ziel, paket, in_start=KOPF, in_end=ende)
struct.pack_into("<BBHIIH", paket, 0, 0x44, n, seq, idx, (t_ns // 1000) & 0xFFFFFFFF,
                 0 if stau else lvl)
kanal.write(memoryview(paket)[:ende])
idx += n
seq = (seq + 1) & 0xFFFF
t_letzt_ns = time.monotonic_ns()
```

1. `n` Datensätze = `n × 12` Byte **direkt hinter den Kopf** in `paket` lesen
   (`in_start=KOPF`), in einer einzigen I²C-Übertragung.
2. Den Kopf **vorne** in denselben Puffer schreiben (`pack_into`): Typ `'D'` (0x44), Anzahl,
   Paketzähler, Nummer der ersten Messung, Zeitstempel in µs, FIFO-Füllstand.
   Im Stau wird `lvl = 0` gesendet, weil der Zeitstempel dann nicht zum Füllstand passt
   (der FIFO stand ja still). Der PC ignoriert solche Zeitpunkte für die Ratenmessung.
3. `memoryview(paket)[:ende]` übergibt genau die belegten Bytes, **ohne Kopie**.
4. Nummer und Zähler weiterzählen. `& 0xFFFF` lässt den 16-Bit-Zähler bei 65535 auf 0 umspringen.

#### Fehlerbehandlung (290–300)

```python
except Exception as e:
    try:
        sende_text(f"fehler,{type(e).__name__}: {e}")
        time.sleep(0.2)
        for verbindung in ble.connections:
            verbindung.disconnect()
    except Exception:
        pass
    time.sleep(1)
```

Jeder unerwartete Fehler in der Verbindungsschleife wird an den PC gemeldet, dann wird die
Verbindung getrennt. Danach geht es oben in `while True` weiter: wieder werben. Der PC
verbindet sich automatisch neu und schickt `W`, und die Messung läuft mit einer (gezählten)
Lücke weiter. Das Board stürzt also nicht ab und muss nicht neu eingeschaltet werden.

---

## 6. Das Übertragungsprotokoll (Byte für Byte)

Alle Zahlen sind **little endian** (niederwertiges Byte zuerst), wie im Arm-Prozessor und
im PC üblich.

### 6.1 Datenpaket (Board → PC)

| Byte | Typ | Feld | Bedeutung |
|---|---|---|---|
| 0 | `uint8` | Typ | immer `0x44` (`'D'`) |
| 1 | `uint8` | `n` | Anzahl Datensätze in diesem Paket (1–41) |
| 2–3 | `uint16` | `seq` | Paketzähler pro Verbindung (zur Diagnose) |
| 4–7 | `uint32` | `idx` | Nummer der ersten Messung in diesem Paket seit Messstart |
| 8–11 | `uint32` | `t_us` | Board-Zeit in Mikrosekunden beim Lesen des FIFO-Status (läuft nach 71,6 min über, der PC rechnet das heraus) |
| 12–13 | `uint16` | `lvl` | Datensätze im FIFO zu diesem Zeitpunkt (0 = Zeitstempel ungültig) |
| 14 … | | Daten | `n` Datensätze à 12 Byte |

Ein Datensatz (12 Byte):

| Byte | Typ | Wert | Umrechnung am PC (Standard ±16 g / ±2000 °/s) |
|---|---|---|---|
| 0–1 | `int16` | gx | × 70 m°/s = × 0,0012217 rad/s |
| 2–3 | `int16` | gy | " |
| 4–5 | `int16` | gz | " |
| 6–7 | `int16` | ax | × 0,488 mg = × 0,0047857 m/s² |
| 8–9 | `int16` | ay | " |
| 10–11 | `int16` | az | " |

**Wie der PC daraus die Zeit macht:** Die neueste Messung im FIFO (`idx + lvl − 1`)
entstand ungefähr zum Zeitpunkt `t_us`. Aus vielen solchen Paaren (Nummer, Board-Zeit)
legt der PC eine Ausgleichsgerade. Die Steigung ist die **echte** Messrate des Sensors
(gemessen: 843,4 Hz statt nominell 833 Hz). Jede Messung bekommt dann die Zeit
`t = (idx − idx_start) / Rate`, genauer als jeder einzelne Zeitstempel.

### 6.2 Textpaket (Board → PC)

| Byte | Inhalt |
|---|---|
| 0 | `0x54` (`'T'`) |
| 1 | Länge `L` des Texts |
| 2 … 2+L | Text (UTF-8) |

Mögliche Texte:

| Text | Wann |
|---|---|
| `start,v3,odr=…,g=…,dps=…,paket=…,proben=…,intervall=…,fifo_burst=…` | nach `S` |
| `weiter,v3,odr=…,paket=…,proben=…,intervall=…,luecke=…` | nach `W` |
| `akku,<volt>,<lädt 0/1>` | alle 10 s |
| `ueberlauf,<anzahl>` | FIFO war voll, so viele Messungen fehlen |
| `nicht_gestartet` | `W` ohne vorheriges `S` |
| `fehler,<Typ>: <Text>` | unerwarteter Fehler, danach trennt das Board |

### 6.3 Befehle (PC → Board)

| Befehl | Wirkung |
|---|---|
| `S,833,16,2000` | neue Messung: Rate (12/26/52/104/208/416/833/1666 Hz), ±g (2/4/8/16), ±°/s (250/500/1000/2000) |
| `W` | nach Verbindungsabbruch weitermachen, Nummerierung läuft weiter |
| `X` | Senden anhalten |

### 6.4 Mehrere Pakete in einer Notification

Wegen der Anhänge-Eigenheit des PacketBuffers (5.10) kann eine Notification z. B.
`[Datenpaket][Textpaket]` enthalten. Der Empfänger liest deshalb immer: Typbyte ansehen →
Länge bestimmen (aus `n` bzw. `L`) → Paket abschneiden → mit dem Rest weitermachen.

---

## 7. Die Register des IMU-Chips

Quelle: Datenblatt LSM6DS3TR-C (ST, DocID030071). Nur die Register, die der Code benutzt:

| Adresse | Name | Was der Code hineinschreibt / liest |
|---|---|---|
| `0x0F` | `WHO_AM_I` | Lesen: muss `0x6A` sein |
| `0x10` | `CTRL1_XL` | Bits 7–4 `ODR_XL` (Rate), Bits 3–2 `FS_XL` (Bereich) |
| `0x11` | `CTRL2_G` | Bits 7–4 `ODR_G` (Rate), Bits 3–2 `FS_G` (Bereich) |
| `0x12` | `CTRL3_C` | `0x01` = `SW_RESET`; `0x44` = `BDU` (Bit 6) + `IF_INC` (Bit 2) |
| `0x08` | `FIFO_CTRL3` | `0x09`: Gyro und Beschleunigung ohne Dezimierung in den FIFO |
| `0x0A` | `FIFO_CTRL5` | Bits 6–3 FIFO-Rate, Bits 2–0 Modus: `000` Bypass, `001` FIFO (hält an), `110` Continuous (überschreibt) |
| `0x3A` | `FIFO_STATUS1` | `DIFF_FIFO[7:0]`: Wörter im FIFO, untere 8 Bit |
| `0x3B` | `FIFO_STATUS2` | Bit 6 `OVER_RUN`, Bit 5 `FIFO_FULL_SMART`, Bits 2–0 `DIFF_FIFO[10:8]` |
| `0x3C`/`0x3D` | `FIFO_STATUS3/4` | `FIFO_PATTERN[9:0]`: welcher Wert als nächstes kommt |
| `0x3E`/`0x3F` | `FIFO_DATA_OUT_L/H` | Die FIFO-Ausgabe, 16 Bit pro Wort, beim Burst springt die Adresse von `0x3F` zurück auf `0x3E` |

**Raten-Codes** (`ODR_*`, 4 Bit): `0001` 12,5 Hz · `0010` 26 Hz · `0011` 52 Hz · `0100` 104 Hz ·
`0101` 208 Hz · `0110` 416 Hz · `0111` 833 Hz · `1000` 1,66 kHz (Gyro max.).

**Bereichs-Codes und Auflösung:**

| Beschleunigung `FS_XL` | ±Bereich | Auflösung pro Bit |
|---|---|---|
| `00` | 2 g | 0,061 mg |
| `10` | 4 g | 0,122 mg |
| `11` | 8 g | 0,244 mg |
| `01` | 16 g | 0,488 mg |

| Gyro `FS_G` | ±Bereich | Auflösung pro Bit |
|---|---|---|
| `00` | 250 °/s | 8,75 m°/s |
| `01` | 500 °/s | 17,5 m°/s |
| `10` | 1000 °/s | 35 m°/s |
| `11` | 2000 °/s | 70 m°/s |

Kleinerer Bereich = feinere Auflösung, aber früheres Übersteuern. Der PC meldet am Ende,
wenn ein Wert am Bereichsende anlag.

**FIFO-Größe:** 4096 Byte = 2048 Wörter = 341 vollständige Datensätze = **0,41 s bei 833 Hz**.
So lange darf der Funk ins Stocken geraten, ohne dass etwas verloren geht.

---

## 8. Die Hauptschleife als Ablaufdiagramm

```mermaid
flowchart TD
    A[Werben] --> B{verbunden?}
    B -- nein --> B
    B -- ja --> C[Befehl lesen]
    C -->|S| S[Intervall 7,5 ms<br/>Sensor konfigurieren<br/>idx = 0<br/>start-Meldung]
    C -->|W| W[Intervall 7,5 ms<br/>nach_luecke<br/>weiter-Meldung]
    C -->|X / nichts| L{läuft?}
    S --> L
    W --> L
    L -- nein --> P[5 ms schlafen] --> C
    L -- ja --> AK{10 s um?} -->|ja| AKM[akku-Meldung] --> F
    AK -->|nein| F[FIFO-Status lesen]
    F --> ST{Stau und leer?}
    ST -- ja --> U[nach_luecke<br/>ueberlauf-Meldung] --> C
    ST -- nein --> M{Muster ≠ 0?}
    M -- ja --> MV[Rest verwerfen] --> C
    M -- nein --> R{volles Paket<br/>oder 20 ms um<br/>oder Stau?}
    R -- nein --> Z[1 ms schlafen] --> C
    R -- ja --> RS[n Datensätze lesen<br/>Kopf packen<br/>senden] --> C
    C -.->|Verbindung weg| A
```

---

## 9. Sonderfälle: Überlauf, Verbindungsabbruch, Fehler

| Situation | Was passiert | Ergebnis am PC |
|---|---|---|
| **Funk zu langsam** (z. B. 1666 Hz, oder der PC funkt gerade anderweitig) | FIFO läuft voll und hält an → Stau → alles Gespeicherte wird noch gesendet → FIFO neu → `ueberlauf,n` | Lücke von `n` Messungen in `idx`, Zeitachse bleibt korrekt, Warnung im Terminal |
| **Verbindung reißt ab** | Board merkt es (`ble.connected` falsch), wirbt neu. Messzustand bleibt | PC verbindet neu, schickt `W` → `weiter,…,luecke=n` |
| **Board war aus** (Akku leer, Reset) | Board kennt keine laufende Messung | Antwort `nicht_gestartet`, PC startet neu und verschiebt die Nummern selbst |
| **Fehler im Code** | `fehler,…` an den PC, Verbindung trennen, neu werben | wie Verbindungsabbruch |
| **IMU antwortet nicht** | Abbruch beim Einschalten mit `RuntimeError` auf der USB-Konsole | Board wirbt nicht, PC findet es nicht |

---

## 10. Gemessene Leistung

Am 29.10.2026 am echten Board mit dem Windows-PC gemessen (30 s, Board ruhig):

| Größe | Wert |
|---|---|
| Messrate eingestellt / tatsächlich | 833 Hz / **843,4 Hz** |
| Empfangene Messungen pro Sekunde | 844 |
| Verloren | **0** |
| Funk-Datenrate | 10,6 kB/s |
| Pakete pro Sekunde | 34 |
| Datensätze pro Paket (Mittel) | 24,5 |
| Byte pro Messung (inkl. Kopf) | 12,6 |
| Verbindungsintervall | 7,5 ms |
| Rauschen in Ruhe (Standardabw.) | Beschl. 0,025 m/s², Gyro 0,002–0,003 rad/s |
| I²C: 492 Byte lesen / Status lesen | 11,25 ms / 0,27 ms |

Bei 1666 Hz kommen ~78 % an (der Funk schafft netto ~15 kB/s, nötig wären ~21 kB/s), die
fehlenden 22 % werden zu sauberen Lücken.

---

## 11. Bibliotheken auf dem Board

Im Ordner `CIRCUITPY/lib`:

| Bibliothek | Gebraucht? |
|---|---|
| `adafruit_ble` | **ja**: Dienst, Werbung, Verbindungen |
| `adafruit_bus_device` | wird von anderen Adafruit-Bibliotheken gebraucht, schadet nicht |
| `adafruit_register` | dito |
| `adafruit_lsm6ds` | **nein, nicht mehr** (v3 spricht die Register direkt an). Kann bleiben |

---

## 12. Grenzen und bekannte Eigenheiten

- **Maximal 833 Hz ohne Verluste.** Begrenzt durch den Bluetooth-Durchsatz, nicht durch den
  Sensor oder die Rechenleistung.
- **Mac:** macOS erlaubt oft nur 15 ms Verbindungsintervall statt 7,5 ms. Dann schafft der Funk
  weniger, und 833 Hz kann Lücken bekommen. Dann `--rate 416` nehmen.
- **Der Sensortakt weicht ~1 % ab.** Das ist normal (interner Oszillator) und wird am PC herausgerechnet.
- **Gier (Drehung um die Senkrechte)** kann der Sensor ohne Magnetometer nicht absolut
  bestimmen, das ist eine Grenze der Hardware, nicht des Codes.
- **Die ersten Gyro-Werte nach dem Einschalten** sind noch nicht eingeschwungen (am Board
  beobachtet: in den ersten Zehntelsekunden Werte bis ~100 °/s bei ruhendem Board). Die liegen
  bei uns in der Kalibrierphase, die der PC ohnehin erst bei Ruhe abschließt.
- **Das Voll-Flag im FIFO-Modus kam am Board nicht zuverlässig an** (ohne den Wächter blieb
  das Board nach dem dritten Überlauf hängen). Ob das am Chip oder am Lesezeitpunkt liegt,
  ist nicht geklärt. Der Wächter fängt beides ab.
- **Stromverbrauch** wurde nicht gemessen. Höhere Rate und kürzeres Intervall brauchen mehr
  als v2, der 250-mAh-Akku sollte trotzdem viele Stunden halten.

---

## 13. Was sich gegenüber v1/v2 geändert hat

| | v1 | v2 | v3 |
|---|---|---|---|
| Messung | Python fragt 20×/s ab | dito, feste Taktung | **Sensor misst selbst, FIFO** |
| Bibliothek für die IMU | `adafruit_lsm6ds` | dito | **Register direkt** |
| Format | Text | Text + Zähler + ms | **binär, roh, 16 Bit** |
| BLE-Dienst | Nordic UART (20-Byte-Stücke) | dito | **eigener Dienst, PacketBuffer, bis 509 Byte** |
| Verbindungsintervall | was der PC wählt (30 ms) | dito | **7,5 ms angefordert** |
| Messrate | 18,4 Hz | 20 Hz | **843 Hz** |
| Gyro-Bereich | ±250 °/s (übersteuerte) | ±2000 °/s | wählbar, Standard ±2000 °/s |
| Kalibrierung | keine | auf dem Board | **auf dem PC** (mehr Daten, genauer) |
| Lücken | unerkannt | erkannt (Zähler) | **erkannt, Zeitachse bleibt korrekt** |
| Fehler | Absturz | Absturz | **Meldung + automatisch weiter** |

---

## 14. Begriffe

| Begriff | Erklärung |
|---|---|
| **IMU** | Inertial Measurement Unit, hier Beschleunigungssensor + Gyroskop in einem Chip |
| **Gyroskop** | misst Drehgeschwindigkeit (rad/s bzw. °/s) um drei Achsen |
| **ODR** | Output Data Rate, wie oft der Sensor pro Sekunde misst |
| **FIFO** | First In, First Out: Warteschlangen-Speicher im Sensor, ältester Wert kommt zuerst raus |
| **Wort** | ein 16-Bit-Wert (2 Byte) im FIFO |
| **Datensatz** | 6 Wörter = eine Messung aller Achsen: gx gy gz ax ay az |
| **I²C** | serieller Zwei-Draht-Bus zwischen Mikrocontroller und Sensor |
| **Register** | einzelne Speicherstelle im Sensor zum Einstellen oder Auslesen |
| **Burst** | mehrere Bytes in einer einzigen Busübertragung lesen |
| **BLE** | Bluetooth Low Energy |
| **Advertising** | das Board ruft regelmäßig "hier bin ich", damit der PC es findet |
| **Service / Characteristic** | Dienst / Datenfeld eines BLE-Geräts |
| **Notify** | Board schickt neue Daten von sich aus an den PC |
| **MTU** | Maximum Transmission Unit, größtes Paket, das beide Seiten akzeptieren (hier 512 → 509 Byte Nutzlast) |
| **Verbindungsintervall** | Abstand der Zeitpunkte, an denen PC und Board Daten austauschen (7,5 ms – 4 s) |
| **PacketBuffer** | CircuitPython-Objekt, das BLE-Pakete effizient sendet und empfängt |
| **little endian** | Bytereihenfolge: niederwertiges Byte zuerst |
| **monotonic_ns** | Zeit seit Start in Nanosekunden, die nie rückwärts läuft |
