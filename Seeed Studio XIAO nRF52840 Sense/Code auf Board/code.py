# XIAO nRF52840 Sense: IMU-Rohdaten mit voller Rate per Bluetooth streamen (Firmware v3).
#
# Statt jeden Messwert einzeln abzufragen und als Text zu schicken, misst der
# Sensor selbst im festen Takt (bis 1666 Hz) und sammelt die Werte in seinem
# 4-KB-FIFO. Das Board liest den FIFO in einem Rutsch per I2C aus und schickt
# die rohen 16-Bit-Werte binär in großen BLE-Paketen (bis 509 Byte, je nach MTU).
#
# Protokoll (little endian), alles über eine Characteristic (Notify + Write):
#   Board -> PC, Datenpaket:  "D" n seq idx t_us lvl  + n * (gx gy gz ax ay az als int16)
#                             <BBHIIH> = 14 Byte Kopf
#       idx  = Nummer der ersten Probe seit Messstart (Lücke = verlorene Proben)
#       t_us = Board-Zeit in µs beim Auslesen, lvl = Proben im FIFO zu dem Zeitpunkt
#              -> die neueste Probe idx+lvl-1 entstand ungefähr bei t_us (lvl = 0: ungültig)
#   Board -> PC, Text:        "T" len text      (Akku, Start-Info, Fehler)
#   PC -> Board, Befehle:     "S,<odr>,<g>,<dps>"  neue Messung starten
#                             "W"                  nach Verbindungsabbruch weitermachen
#                             "X"                  anhalten
import time, struct, board, digitalio, busio, analogio, _bleio
from adafruit_ble import BLERadio
from adafruit_ble.advertising.standard import ProvideServicesAdvertisement
from adafruit_ble.attributes import Attribute
from adafruit_ble.characteristics import Characteristic, ComplexCharacteristic
from adafruit_ble.services import Service
from adafruit_ble.uuid import VendorUUID

FIRMWARE = "v3"

# --- Sensor LSM6DS3TR-C, Register direkt (ohne Bibliothek, damit Burst-Lesen geht) ---
ADR = 0x6A
WHO_AM_I, CTRL1_XL, CTRL2_G, CTRL3_C = 0x0F, 0x10, 0x11, 0x12
FIFO_CTRL3, FIFO_CTRL5, FIFO_STATUS1, FIFO_DATA = 0x08, 0x0A, 0x3A, 0x3E
ODR_CODE = {12: 1, 26: 2, 52: 3, 104: 4, 208: 5, 416: 6, 833: 7, 1666: 8}
ACC_CODE = {2: 0, 4: 2, 8: 3, 16: 1}            # FS_XL-Bits je Bereich in g
GYRO_CODE = {250: 0, 500: 1, 1000: 2, 2000: 3}  # FS_G-Bits je Bereich in °/s

imu_pwr = digitalio.DigitalInOut(board.IMU_PWR)
imu_pwr.direction = digitalio.Direction.OUTPUT
imu_pwr.value = True
time.sleep(0.1)

i2c = busio.I2C(board.IMU_SCL, board.IMU_SDA, frequency=400000)
while not i2c.try_lock():
    pass
_w = bytearray(2)
_r = bytearray(4)


def schreibe(reg, wert):
    _w[0], _w[1] = reg, wert
    i2c.writeto(ADR, _w)


def lese(reg, n):
    i2c.writeto_then_readfrom(ADR, bytes((reg,)), _r, in_end=n)
    return _r


_status_reg = bytes((FIFO_STATUS1,))


def fifo_status():
    """(Wörter im FIFO, voll/übergelaufen, Muster-Position) - ein Datensatz sind 6 Wörter."""
    i2c.writeto_then_readfrom(ADR, _status_reg, _r)
    s = _r
    return ((s[1] & 0x07) << 8) | s[0], s[1] & 0x60, ((s[3] & 0x03) << 8) | s[2]


def sensor_start(odr, g, dps):
    schreibe(CTRL3_C, 0x01)  # Software-Reset
    time.sleep(0.05)
    schreibe(CTRL3_C, 0x44)  # BDU + Adresse automatisch weiterzählen
    schreibe(CTRL1_XL, (ODR_CODE[odr] << 4) | (ACC_CODE[g] << 2))
    schreibe(CTRL2_G, (ODR_CODE[odr] << 4) | (GYRO_CODE[dps] << 2))
    schreibe(FIFO_CTRL3, 0x09)  # Gyro + Beschleunigung ohne Dezimierung in den FIFO
    fifo_neu(odr)


def fifo_neu(odr):
    schreibe(FIFO_CTRL5, 0)  # Bypass = FIFO leeren
    # FIFO-Modus: hält bei vollem Puffer an. Der Continuous-Modus würde stattdessen
    # alte Werte überschreiben, und beim Lesen verrutschen dann die Datensätze.
    schreibe(FIFO_CTRL5, (ODR_CODE[odr] << 3) | 0b001)


if lese(WHO_AM_I, 1)[0] != 0x6A:
    raise RuntimeError("IMU antwortet nicht (WHO_AM_I falsch)")


def fifo_burst_test():
    """Prüft, ob der Sensor beim Burst-Lesen am FIFO-Ende zurückspringt (sonst ginge nur Wort für Wort)."""
    sensor_start(104, 16, 2000)
    time.sleep(0.15)
    vorher = fifo_status()[0]
    i2c.writeto_then_readfrom(ADR, bytes((FIFO_DATA,)), bytearray(48))
    nachher = fifo_status()[0]
    schreibe(CTRL1_XL, 0)
    schreibe(CTRL2_G, 0)
    return vorher - nachher >= 12  # 24 Wörter gelesen, währenddessen kommen bis zu 12 neue dazu


FIFO_BURST_OK = fifo_burst_test()

# --- Akku ------------------------------------------------------------------------
# Spannungsteiler 1 MΩ / 510 kΩ an P0.31, READ_BATT_ENABLE (P0.14) dauerhaft LOW
# (laut Seeed-Wiki nie HIGH, solange ein Akku dranhängt).
batt_en = digitalio.DigitalInOut(board.READ_BATT_ENABLE)
batt_en.direction = digitalio.Direction.OUTPUT
batt_en.value = False
vbatt = analogio.AnalogIn(board.VBATT)
laden = digitalio.DigitalInOut(board.CHARGE_STATUS)  # LOW = lädt
laden.pull = digitalio.Pull.UP
AKKU_ALLE_NS = 10000000000


def akku_text():
    roh = sum(vbatt.value for _ in range(16)) / 16
    spannung = roh / 65535 * vbatt.reference_voltage * 1510 / 510
    return f"akku,{spannung:.3f},{0 if laden.value else 1}"


# --- Bluetooth -------------------------------------------------------------------
class Kanal(ComplexCharacteristic):
    """Eine Characteristic für beide Richtungen, gebunden als PacketBuffer.

    PacketBuffer schickt jede write()-Portion als eine Notification bis zur
    ausgehandelten Paketgröße und puffert eine zweite, während die erste läuft.
    """

    def __init__(self):
        super().__init__(uuid=VendorUUID("5a1b0002-8f2e-4c3d-9a7b-1c2d3e4f5a6b"),
                         properties=Characteristic.NOTIFY | Characteristic.WRITE_NO_RESPONSE,
                         read_perm=Attribute.OPEN, write_perm=Attribute.OPEN, max_length=512)

    def bind(self, service):
        return _bleio.PacketBuffer(super().bind(service), buffer_size=4, max_packet_size=512)


class ImuService(Service):
    uuid = VendorUUID("5a1b0001-8f2e-4c3d-9a7b-1c2d3e4f5a6b")
    kanal = Kanal()


ble = BLERadio()
ble.name = "XIAO-IMU"
dienst = ImuService()
kanal = dienst.kanal
adv = ProvideServicesAdvertisement(dienst)

KOPF = struct.calcsize("<BBHIIH")
paket = bytearray(512)
befehl = bytearray(512)
fifo_ziel = bytes((FIFO_DATA,))
_wegwerf = bytearray(12)


def sende_text(text):
    roh = text.encode()[:250]
    kanal.write(struct.pack("<BB", 0x54, len(roh)) + roh)


def lies_befehl():
    n = kanal.readinto(befehl)
    return bytes(befehl[:n]).decode() if n else ""


def schnelles_intervall():
    """Verbindungsintervall auf 7.5 ms drücken: der Durchsatz hängt fast nur davon ab
    (gemessen: 30 ms -> 7 kB/s, 7.5 ms -> 19 kB/s). Direkt nach dem Verbinden
    überschreibt der Standard-Verbindungsaufbau die Anfrage, daher erst beim
    Messstart und mit Warten, bis der PC zugestimmt hat."""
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


def paketgroesse():
    platz = min(kanal.outgoing_packet_length, len(paket))
    return platz, (platz - KOPF) // 12


# Messzustand bleibt über Verbindungsabbrüche erhalten, damit "W" nahtlos weitermacht.
# idx = Nummer der ältesten Probe im FIFO; idx_neu/t_neu_ns = neueste bekannte Probe
# und wann sie gesehen wurde, daraus wird nach einer Lücke die Nummer weitergezählt.
odr, idx, laeuft, gestartet = 833, 0, False, False
idx_neu, t_neu_ns = -1, 0
t_letzt_ns = t_daten_ns = 0  # letztes Senden / zuletzt Daten im FIFO gesehen
stau = False  # FIFO lief voll und hat angehalten, wird gerade leergelesen


def nach_luecke():
    """FIFO neu starten, Probennummer um die verpasste Zeit weiterzählen. Liefert die Lücke."""
    global idx, idx_neu, t_neu_ns, t_daten_ns, stau
    fifo_neu(odr)
    jetzt = time.monotonic_ns()
    luecke = max(0, idx_neu + 1 + int((jetzt - t_neu_ns) * odr / 1e9) - idx)
    idx += luecke
    idx_neu, t_neu_ns, t_daten_ns, stau = idx - 1, jetzt, jetzt, False
    return luecke


while True:
    ble.start_advertising(adv)
    while not ble.connected:
        pass
    ble.stop_advertising()
    laeuft = False
    akku_zuletzt = 0
    seq = 0
    try:
        while ble.connected:
            cmd = lies_befehl()
            if cmd.startswith("S"):
                _, o, g, dps = cmd.strip().split(",")
                odr = int(o)
                intervall = schnelles_intervall()
                sensor_start(odr, int(g), int(dps))
                idx, idx_neu, t_neu_ns, stau = 0, -1, time.monotonic_ns(), False
                laeuft = gestartet = True
                t_letzt_ns = t_daten_ns = time.monotonic_ns()
                platz, pro_paket = paketgroesse()
                sende_text(f"start,{FIRMWARE},odr={odr},g={g},dps={dps},paket={platz},proben={pro_paket},"
                           f"intervall={intervall},fifo_burst={FIFO_BURST_OK}")
                akku_zuletzt = 0
            elif cmd.startswith("W"):
                if not gestartet:  # Board wurde zwischendurch neu gestartet
                    sende_text("nicht_gestartet")
                elif not laeuft:
                    # Proben während der Funkstille zählen als verloren, damit die Zeitachse stimmt
                    intervall = schnelles_intervall()
                    luecke = nach_luecke()
                    laeuft = True
                    platz, pro_paket = paketgroesse()
                    sende_text(f"weiter,{FIRMWARE},odr={odr},paket={platz},proben={pro_paket},"
                               f"intervall={intervall},luecke={luecke}")
            elif cmd.startswith("X"):
                laeuft = False
            if not laeuft:
                time.sleep(0.005)
                continue

            if time.monotonic_ns() - akku_zuletzt >= AKKU_ALLE_NS:
                sende_text(akku_text())
                akku_zuletzt = time.monotonic_ns()

            t_ns = time.monotonic_ns()
            woerter, voll, muster = fifo_status()
            if woerter >= 6:
                t_daten_ns = t_ns
            elif t_ns - t_daten_ns > 50000000 + 2000000000 // odr:
                voll = True  # Wächter: FIFO hat angehalten, ohne das Voll-Flag zu setzen
            if voll or woerter >= 2040:
                # Funk kam nicht hinterher, FIFO ist voll und hat angehalten (FIFO-Modus
                # überschreibt nichts, der Inhalt bleibt gültig): erst leer lesen
                stau = True
            if stau and woerter < 6:
                # leer gelesen (4096 Byte sind keine ganze Zahl Datensätze, ein Rest bleibt)
                sende_text(f"ueberlauf,{nach_luecke()}")
                continue
            if muster:  # nicht am Datensatz-Anfang: angefangenen Datensatz verwerfen
                if woerter >= 6 - muster:
                    i2c.writeto_then_readfrom(ADR, fifo_ziel, _wegwerf, in_end=(6 - muster) * 2)
                else:
                    time.sleep(0.001)  # Rest des Datensatzes ist noch nicht gemessen
                continue
            lvl = woerter // 6
            if not stau and lvl:
                idx_neu, t_neu_ns = idx + lvl - 1, t_ns
            # volle Pakete abwarten (weniger Overhead), aber höchstens 20 ms Verzögerung
            if not stau and lvl < pro_paket and (lvl == 0 or t_ns - t_letzt_ns < 20000000):
                time.sleep(0.001)
                continue
            n = min(lvl, pro_paket)
            ende = KOPF + n * 12
            i2c.writeto_then_readfrom(ADR, fifo_ziel, paket, in_start=KOPF, in_end=ende)
            # lvl = 0 im Stau: dann passt der Zeitstempel nicht zur Füllung, PC ignoriert ihn
            struct.pack_into("<BBHIIH", paket, 0, 0x44, n, seq, idx, (t_ns // 1000) & 0xFFFFFFFF,
                             0 if stau else lvl)
            kanal.write(memoryview(paket)[:ende])
            idx += n
            seq = (seq + 1) & 0xFFFF
            t_letzt_ns = time.monotonic_ns()
    except Exception as e:
        # Unerwarteter Fehler: melden und Verbindung trennen. Der PC verbindet sich
        # neu und schickt "W", der Messzustand oben bleibt erhalten.
        try:
            sende_text(f"fehler,{type(e).__name__}: {e}")
            time.sleep(0.2)
            for verbindung in ble.connections:
                verbindung.disconnect()
        except Exception:
            pass
        time.sleep(1)
