# Wackelstein-Sensor: Programm für den Seeed XIAO nRF52840 Sense (CircuitPython)
#
# Der Bewegungssensor (IMU LSM6DS3TR-C) misst selbstständig im festen Takt die
# Drehrate (Gyroskop, 3 Achsen) und die Beschleunigung (3 Achsen) und sammelt die
# Werte in seinem eigenen Zwischenspeicher, dem FIFO (4 KB). Dieses Programm holt
# den FIFO regelmäßig in einem Rutsch ab und schickt die rohen Zahlen per
# Bluetooth an den Mac.
#
# Auf dem Board wird nichts gespeichert. Bei 416 Messungen pro Sekunde fallen
# 5 kB pro Sekunde an. Der FIFO fasst davon nur knapp 0,8 s, und der freie
# Arbeitsspeicher des Boards würde auch nur für wenige Sekunden reichen. Deshalb
# wird laufend in kleinen Paketen gesendet, und erst der Mac setzt alles zu einer
# CSV-Datei zusammen.
#
# Befehle vom Mac (Text):  START  Messung beginnen
#                          STOP   Messung beenden
#                          AKKU   Akkuspannung schicken
#
# Pakete an den Mac, Zahlen im little-endian-Format:
#   Datenpaket  'D', n, idx, t_us, fifo, danach n Messpunkte
#       n      Anzahl der Messpunkte in diesem Paket
#       idx    Nummer des ersten Messpunkts seit START. Fehlen Nummern, sind Werte verloren
#       t_us   Board-Uhr in Mikrosekunden, als der Füllstand des FIFO gelesen wurde
#       fifo   so viele Messpunkte lagen da im FIFO. Der neueste davon (idx + fifo - 1)
#              ist also ungefähr zur Zeit t_us entstanden. Daraus rechnet der Mac die
#              genaue Messrate aus, denn der Takt des Sensors weicht etwa 1 % ab.
#       Ein Messpunkt sind 6 Zahlen int16 (12 Byte): gx gy gz ax ay az, Rohwerte des Sensors
#   Textpaket   'T', Länge, Text   (Start-Info, Akku, Hinweise)

import time
import struct
import board
import busio
import digitalio
import analogio
import _bleio
from adafruit_ble import BLERadio
from adafruit_ble.advertising.standard import ProvideServicesAdvertisement
from adafruit_ble.attributes import Attribute
from adafruit_ble.characteristics import Characteristic, ComplexCharacteristic
from adafruit_ble.services import Service
from adafruit_ble.uuid import VendorUUID

VERSION = "wackelstein-1"
NAME = "Wackelstein"
DIENST_UUID = "6e57a001-1c4b-4d2e-9f3a-5b8c7d2e1f40"   # muss zu messen.py passen
KANAL_UUID = "6e57a002-1c4b-4d2e-9f3a-5b8c7d2e1f40"

# Einstellungen der Messung. 416 Hz reicht für den Wackelstein gut (die schnellste
# Schwingung, das Kippen, liegt bei etwa 7 Hz) und schafft der Funk zum Mac sicher.
ABTASTRATE = 416      # Messungen pro Sekunde: 104, 208, 416 oder 833
BEREICH_G = 16        # Messbereich Beschleunigung in ±g: 2, 4, 8 oder 16
BEREICH_DPS = 2000    # Messbereich Drehrate in ±°/s: 250, 500, 1000 oder 2000

# Verbindungsintervall in ms: so oft wacht der Funk auf. Beim Messen kurz, damit die
# Daten schnell genug durchgehen, in den Pausen lang, das spart Strom.
MESS_INTERVALL_MS = 15
PAUSE_INTERVALL_MS = 100

# Register des Sensors (Datenblatt LSM6DS3TR-C)
IMU = 0x6A
WHO_AM_I = 0x0F
CTRL1_XL = 0x10       # Beschleunigung: Rate und Messbereich
CTRL2_G = 0x11        # Gyroskop: Rate und Messbereich
CTRL3_C = 0x12        # allgemeine Einstellungen
FIFO_CTRL3 = 0x08     # was in den FIFO kommt
FIFO_CTRL5 = 0x0A     # Rate und Betriebsart des FIFO
FIFO_STATUS1 = 0x3A   # Füllstand (4 Register ab hier)
FIFO_DATA = 0x3E      # Ausgang des FIFO

RATE_BITS = {104: 0b0100, 208: 0b0101, 416: 0b0110, 833: 0b0111}
G_BITS = {2: 0b00, 4: 0b10, 8: 0b11, 16: 0b01}
DPS_BITS = {250: 0b00, 500: 0b01, 1000: 0b10, 2000: 0b11}

# Der FIFO fasst 2048 Werte = 341 Messpunkte. Ist er fast voll, ist der Funk zu lange
# nicht hinterhergekommen, dann wird er neu gestartet (siehe unten).
FIFO_GRENZE = 1800


# Sensor einschalten: Er hat auf dem XIAO Sense einen eigenen Strom-Pin.
imu_strom = digitalio.DigitalInOut(board.IMU_PWR)
imu_strom.direction = digitalio.Direction.OUTPUT
imu_strom.value = True
time.sleep(0.1)

# I2C mit 400 kHz. Den Bus sperren wir einmal für immer: Außer diesem Programm
# benutzt ihn niemand, und so spart jeder der vielen Zugriffe das Sperren.
i2c = busio.I2C(board.IMU_SCL, board.IMU_SDA, frequency=400000)
while not i2c.try_lock():
    pass


def register_schreiben(register, wert):
    i2c.writeto(IMU, bytes((register, wert)))


kennung = bytearray(1)
i2c.writeto_then_readfrom(IMU, bytes((WHO_AM_I,)), kennung)
if kennung[0] != 0x6A:
    raise RuntimeError("IMU antwortet nicht (WHO_AM_I falsch)")

register_schreiben(CTRL3_C, 0x01)          # Sensor zurücksetzen
time.sleep(0.05)
register_schreiben(CTRL3_C, 0x44)          # BDU: nie halb alte, halb neue Werte; Adresse zählt beim Lesen weiter
register_schreiben(FIFO_CTRL3, 0b001001)   # Gyroskop und Beschleunigung, jeden Messpunkt
register_schreiben(FIFO_CTRL5, 0)          # FIFO vorerst aus


# Der Sensor misst nur, solange der Mac verbunden ist (das Messprogramm läuft). Dann ist
# das Gyroskop beim Start einer Messung schon eingeschwungen, denn direkt nach dem
# Einschalten wandert sein Nullpunkt noch ein paar Sekunden. Ohne Verbindung schläft er
# und braucht nur ein paar µA statt etwa 1 mA.
def sensor_an():
    register_schreiben(CTRL1_XL, RATE_BITS[ABTASTRATE] << 4 | G_BITS[BEREICH_G] << 2)
    register_schreiben(CTRL2_G, RATE_BITS[ABTASTRATE] << 4 | DPS_BITS[BEREICH_DPS] << 2)


def sensor_aus():
    register_schreiben(FIFO_CTRL5, 0)
    register_schreiben(CTRL1_XL, 0)
    register_schreiben(CTRL2_G, 0)


def intervall_wuenschen(ms):
    """Verbindungsintervall beim Mac anfragen. Kurz beim Messen (Durchsatz), lang in den
    Pausen: Dann wacht der Funk seltener auf. Der Mac darf ablehnen, das ist kein Fehler."""
    try:
        ble.connections[0].connection_interval = ms
    except Exception:
        pass


sensor_aus()


def fifo_neu_starten():
    register_schreiben(FIFO_CTRL5, 0)      # aus, das leert ihn
    # FIFO-Modus: Wenn er voll ist, hält er an, statt alte Werte zu überschreiben.
    # Beim Überschreiben könnten die Messpunkte beim Lesen verrutschen.
    register_schreiben(FIFO_CTRL5, RATE_BITS[ABTASTRATE] << 3 | 0b001)


# Puffer werden einmal angelegt und dann immer wieder benutzt. In CircuitPython
# kostet jedes neue Objekt Zeit, und wenn viele entstehen, muss der Speicher
# aufgeräumt werden. Das hält das Programm jedes Mal kurz an.
status = bytearray(4)
STATUS_ADRESSE = bytes((FIFO_STATUS1,))
DATEN_ADRESSE = bytes((FIFO_DATA,))
KOPF = "<BBIIH"                            # 'D', n, idx, t_us, fifo
KOPF_LAENGE = struct.calcsize(KOPF)        # 12 Byte
paket = bytearray(512)
befehl = bytearray(64)
wegwerfen = bytearray(12)                  # für angefangene Messpunkte am FIFO-Ausgang


def fifo_status():
    """Werte im FIFO und Position im Muster (0 = als nächstes kommt gx, Anfang eines Messpunkts)."""
    i2c.writeto_then_readfrom(IMU, STATUS_ADRESSE, status)
    werte = (status[1] & 0x07) << 8 | status[0]
    muster = (status[3] & 0x03) << 8 | status[2]
    return werte, muster


# Akku: Spannungsteiler 1 MΩ / 510 kΩ an VBATT. READ_BATT_ENABLE muss dafür LOW sein
# und bleibt es dauerhaft (laut Seeed-Wiki nie HIGH, solange ein Akku dranhängt).
akku_freigabe = digitalio.DigitalInOut(board.READ_BATT_ENABLE)
akku_freigabe.direction = digitalio.Direction.OUTPUT
akku_freigabe.value = False
akku_pin = analogio.AnalogIn(board.VBATT)
laden_pin = digitalio.DigitalInOut(board.CHARGE_STATUS)  # LOW = lädt gerade
laden_pin.pull = digitalio.Pull.UP


def akku_text():
    # 32 Werte über gut 30 ms verteilt. Beim Senden bricht die Spannung kurz ein, deshalb
    # zählt nur die obere Hälfte: Das kommt der Spannung ohne Last näher.
    werte = []
    for _ in range(32):
        werte.append(akku_pin.value)
        time.sleep(0.001)
    werte.sort()
    mittel = sum(werte[16:]) / 16
    volt = mittel / 65535 * akku_pin.reference_voltage * 1510 / 510
    return "akku,%.3f,%d" % (volt, 0 if laden_pin.value else 1)


# Bluetooth
class Kanal(ComplexCharacteristic):
    """Eine Characteristic für beide Richtungen: Daten zum Mac, Befehle vom Mac.

    Sie wird als PacketBuffer benutzt. Damit wird jedes write() eine Bluetooth-Nachricht
    in voller ausgehandelter Größe (beim Mac meist 182 Byte). Die normalen Streams von
    adafruit_ble schicken nur 20 Byte pro Nachricht, das wäre viel zu langsam.
    Kleine Textpakete können dabei an ein wartendes Datenpaket angehängt werden,
    der Mac liest eine Nachricht deshalb Paket für Paket.
    """

    def __init__(self):
        super().__init__(uuid=VendorUUID(KANAL_UUID),
                         properties=Characteristic.NOTIFY | Characteristic.WRITE_NO_RESPONSE,
                         read_perm=Attribute.OPEN, write_perm=Attribute.OPEN, max_length=512)

    def bind(self, service):
        return _bleio.PacketBuffer(super().bind(service), buffer_size=4, max_packet_size=512)


class WackelsteinDienst(Service):
    uuid = VendorUUID(DIENST_UUID)
    kanal = Kanal()


ble = BLERadio()
ble.name = NAME
dienst = WackelsteinDienst()
kanal = dienst.kanal
werbung = ProvideServicesAdvertisement(dienst)


def sende_text(text):
    roh = text.encode()
    kanal.write(struct.pack("<BB", 0x54, len(roh)) + roh)   # 0x54 = 'T'


def lies_befehl():
    n = kanal.readinto(befehl)
    return bytes(befehl[:n]).decode().strip().upper() if n else ""


while True:
    ble.start_advertising(werbung)
    while not ble.connected:
        time.sleep(0.2)                  # beim Warten auf den Mac fast nur schlafen
    ble.stop_advertising()
    sensor_an()
    intervall_wuenschen(PAUSE_INTERVALL_MS)
    misst = False
    idx = 0

    try:
        while ble.connected:
            text = lies_befehl()
            if text == "START":
                intervall_wuenschen(MESS_INTERVALL_MS)
                platz = min(kanal.outgoing_packet_length, len(paket))
                pro_paket = (platz - KOPF_LAENGE) // 12
                fifo_neu_starten()
                jetzt = time.monotonic_ns()
                idx = 0                          # Nummer des ältesten Messpunkts im FIFO
                idx_neuester = -1                # neuester bekannter Messpunkt ...
                t_neuester = jetzt               # ... und wann er im FIFO lag
                t_gesendet = t_daten = t_akku = jetzt
                misst = True
                sende_text("start,version=%s,rate=%d,g=%d,dps=%d,paket=%d"
                           % (VERSION, ABTASTRATE, BEREICH_G, BEREICH_DPS, pro_paket))
                sende_text(akku_text())
            elif text == "STOP":
                misst = False
                register_schreiben(FIFO_CTRL5, 0)
                sende_text("stop,%d" % idx)
                intervall_wuenschen(PAUSE_INTERVALL_MS)
            elif text == "AKKU":
                sende_text(akku_text())

            if not misst:
                time.sleep(0.05)                 # Befehle kommen im Hintergrund an, 50 ms Reaktion reichen
                continue

            jetzt = time.monotonic_ns()
            if jetzt - t_akku > 10000000000:   # alle 10 s den Akku melden
                sende_text(akku_text())
                t_akku = jetzt

            werte, muster = fifo_status()
            rest = (6 - muster) % 6              # Werte bis zum Anfang des nächsten Messpunkts
            punkte = max(0, werte - rest) // 6   # ganze Messpunkte im FIFO
            if punkte:
                t_daten = jetzt
                idx_neuester, t_neuester = idx + punkte - 1, jetzt

            # Sonderfall Überlauf: Der Funk kam zu lange nicht hinterher, der FIFO ist
            # fast voll. Oder seit 0,25 s kommt nichts mehr an (ein ganz voller FIFO hält
            # an und zeigt dann 0 Werte). Dann den FIFO neu starten und die Nummer um die
            # verpasste Zeit weiterzählen, damit die Zeitachse am Mac stimmt.
            if werte >= FIFO_GRENZE or jetzt - t_daten > 250000000:
                fifo_neu_starten()
                jetzt = time.monotonic_ns()
                neu = idx_neuester + 1 + (jetzt - t_neuester) * ABTASTRATE // 1000000000
                sende_text("luecke,%d" % (neu - idx))
                idx = neu
                idx_neuester, t_neuester, t_daten = idx - 1, jetzt, jetzt
                continue

            # Der echte Sensor steht am FIFO-Ausgang nicht immer am Anfang eines Messpunkts
            # (vor allem kurz nach dem Start des FIFO). Dann die Werte bis zum nächsten
            # Anfang wegwerfen, wie in der alten Firmware. Den FIFO deshalb neu zu starten
            # hilft nicht: Er fängt oft wieder genauso an, und es kämen nie Daten durch.
            if rest:
                if werte >= rest:
                    i2c.writeto_then_readfrom(IMU, DATEN_ADRESSE, wegwerfen, in_end=2 * rest)
                else:
                    time.sleep(0.001)            # der Rest des Messpunkts ist noch nicht gemessen
                continue

            # Gesendet wird erst, wenn ein Paket voll ist (spätestens nach 0,1 s). Bis dahin
            # schläft der Prozessor genau so lange, wie die fehlenden Messpunkte brauchen,
            # statt alle 2 ms nachzufragen. Weniger Aufwachen, weniger Funkpakete, weniger Strom.
            # Der FIFO fasst 0,8 s, da ist genug Luft.
            if punkte < pro_paket and (punkte == 0 or jetzt - t_gesendet < 100000000):
                time.sleep(max(0.005, (pro_paket - punkte) / ABTASTRATE))
                continue
            n = min(punkte, pro_paket)
            ende = KOPF_LAENGE + 12 * n
            # n Messpunkte in einem Rutsch direkt hinter den Kopf lesen. Beim Lesen
            # springt die Adresse am FIFO-Ausgang von selbst zurück (am Board geprüft).
            i2c.writeto_then_readfrom(IMU, DATEN_ADRESSE, paket, in_start=KOPF_LAENGE, in_end=ende)
            struct.pack_into(KOPF, paket, 0, 0x44, n, idx, (jetzt // 1000) & 0xFFFFFFFF, punkte)
            kanal.write(memoryview(paket)[:ende])  # wartet, falls der Funk noch beschäftigt ist
            idx += n
            t_gesendet = time.monotonic_ns()

    except Exception as fehler:
        # Unerwarteter Fehler: dem Mac melden und die Verbindung trennen. Danach wirbt
        # das Board wieder, und der Mac verbindet sich neu.
        try:
            sende_text("fehler," + str(fehler)[:60])
            time.sleep(0.2)
            for verbindung in ble.connections:
                verbindung.disconnect()
        except Exception:
            pass
        time.sleep(1)
    sensor_aus()                                 # Mac weg: Sensor schlafen legen
