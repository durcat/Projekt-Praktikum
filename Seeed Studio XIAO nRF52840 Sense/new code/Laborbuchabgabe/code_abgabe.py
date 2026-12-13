# code_abgabe.py: Board-Code für den Wackelstein
# Läuft als code.py auf dem Seeed XIAO nRF52840 Sense (CircuitPython).
# Gehört zum Laborbucheintrag „Datenaufnahme für den Wackelstein“. Die Angaben
# „Schritt 1“ bis „Schritt 10“ in den Kommentaren beziehen sich auf diesen Eintrag.
#
# Aufgabe (Schritt 1): Der Stein soll seine Bewegung selbst messen und die Daten
# kabellos an den Mac schicken. Gemessen werden die Drehrate (Gyroskop) und die
# Beschleunigung in je 3 Achsen.
#
# Wichtigste Erkenntnis aus dem Datenblatt (Schritt 5): Die IMU LSM6DS3TR-C misst
# selbst in ihrem eigenen Takt und legt die Werte in ihren 4-KB-Zwischenspeicher,
# den FIFO. Ich muss also nicht jeden Messpunkt einzeln im Takt abfragen (das schafft
# CircuitPython nicht gleichmäßig), sondern hole den FIFO blockweise ab und schicke
# die Rohwerte per Bluetooth an den Mac.
#
# Auf dem Board wird nichts gespeichert und nichts umgerechnet (Schritt 2).
# Datenmenge: 416 Messpunkte/s × 6 Werte × 2 Byte = 5 kB/s. Der FIFO ist nach 0,82 s
# voll, und der Arbeitsspeicher des Boards würde auch nur für wenige Sekunden reichen.
# Deshalb wird laufend in Paketen gesendet, und erst der Mac macht daraus die CSV.
#
# Befehle vom Mac (Text, Schritt 8):  START  Messung beginnen
#                                     STOP   Messung beenden
#                                     AKKU   Akkuspannung schicken
#
# Paketformat (little-endian, Schritt 8):
#   Datenpaket  'D' | n | idx | t_us | fifo | n × [gx gy gz ax ay az] (je int16)
#       n      Anzahl der Messpunkte in diesem Paket
#       idx    Nummer des ersten Messpunkts seit START. Fehlen Nummern, sind Werte verloren.
#       t_us   Board-Uhr in µs, als der Füllstand gelesen wurde
#       fifo   so viele Messpunkte lagen da im FIFO. Der neueste davon (Nummer idx + fifo - 1)
#              ist also ungefähr zur Zeit t_us entstanden. Damit bestimme ich am Mac die echte
#              Messrate. Der Sensor hat einen eigenen Taktgeber und ist nicht quarzgenau.
#   Textpaket   'T' | Länge | Text   (Start-Info, Akku, Lücken, Fehler)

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
DIENST_UUID = "6e57a001-1c4b-4d2e-9f3a-5b8c7d2e1f40"   # muss in code.py und messen.py gleich sein (Schritt 8)
KANAL_UUID = "6e57a002-1c4b-4d2e-9f3a-5b8c7d2e1f40"

# Einstellungen der Messung (Entscheidungen aus Schritt 5 und 6):
# Messrate 416 Hz: Beim Kippen mit etwa 7 Hz sind das rund 60 Punkte pro Schwingung, das
# reicht gut. 833 Hz ginge auch, aber am Mac bremst der Funk.
# Größte Messbereiche: Andrehen von Hand und Stöße sollen nicht übersteuern.
ABTASTRATE = 416      # Messpunkte pro Sekunde: 104, 208, 416 oder 833
BEREICH_G = 16        # Messbereich Beschleunigung in ±g: 2, 4, 8 oder 16
BEREICH_DPS = 2000    # Messbereich Drehrate in ±°/s: 250, 500, 1000 oder 2000

# Verbindungsintervall in ms = wie oft der Funk aufwacht (Schritt 6 und 8). Beim Messen
# 15 ms anfragen (Durchsatz), in den Pausen 100 ms (spart Strom). Der Mac entscheidet.
MESS_INTERVALL_MS = 15
PAUSE_INTERVALL_MS = 100

# Register der IMU, aus dem Datenblatt LSM6DS3TR-C herausgeschrieben (Schritt 5)
IMU = 0x6A            # I²C-Adresse
WHO_AM_I = 0x0F       # Antwort 0x6A, zum Prüfen, ob die IMU antwortet
CTRL1_XL = 0x10       # Bits 7–4 Messrate, Bits 3–2 Messbereich der Beschleunigung
CTRL2_G = 0x11        # dasselbe für das Gyroskop
CTRL3_C = 0x12        # Grundeinstellung: Reset, Adress-Zählung, BDU
FIFO_CTRL3 = 0x08     # was in den FIFO kommt
FIFO_CTRL5 = 0x0A     # Bits 6–3 FIFO-Rate, Bits 2–0 Modus
FIFO_STATUS1 = 0x3A   # Anzahl ungelesener Werte und Position im Muster (4 Register ab hier)
FIFO_DATA = 0x3E      # Ausgang des FIFO

# Bitmuster aus dem Datenblatt. Achtung: Beim Messbereich der Beschleunigung nicht der Reihe nach.

RATE_BITS = {104: 0b0100, 208: 0b0101, 416: 0b0110, 833: 0b0111}
G_BITS = {2: 0b00, 4: 0b10, 8: 0b11, 16: 0b01}
DPS_BITS = {250: 0b00, 500: 0b01, 1000: 0b10, 2000: 0b11}

# FIFO-Größe: 4 KB = 2048 Werte à 16 Bit, also 341 Messpunkte à 6 Werte (Schritt 5).
# Ab 1800 Werten ist der Funk zu lange nicht hinterhergekommen, dann wird der FIFO
# neu gestartet (siehe unten).
FIFO_GRENZE = 1800


# Setup (Schritt 7): IMU-Strom an. Die IMU hat auf dem XIAO Sense einen eigenen Strom-Pin.
imu_strom = digitalio.DigitalInOut(board.IMU_PWR)
imu_strom.direction = digitalio.Direction.OUTPUT
imu_strom.value = True
time.sleep(0.1)

# I²C mit 400 kHz (Fast Mode laut Datenblatt). Den Bus sperre ich einmal für immer: Außer
# diesem Programm benutzt ihn niemand, und so spart jeder der vielen Zugriffe das Sperren.
i2c = busio.I2C(board.IMU_SCL, board.IMU_SDA, frequency=400000)
while not i2c.try_lock():
    pass


def register_schreiben(register, wert):
    i2c.writeto(IMU, bytes((register, wert)))


# WHO_AM_I prüfen: Antwortet die IMU?
kennung = bytearray(1)
i2c.writeto_then_readfrom(IMU, bytes((WHO_AM_I,)), kennung)
if kennung[0] != 0x6A:
    raise RuntimeError("IMU antwortet nicht (WHO_AM_I falsch)")

register_schreiben(CTRL3_C, 0x01)          # Reset
time.sleep(0.05)
register_schreiben(CTRL3_C, 0x44)          # BDU (nie halb alte, halb neue Werte) und Adresse zählt beim Lesen weiter
register_schreiben(FIFO_CTRL3, 0b001001)   # Gyroskop und Beschleunigung, jeder Wert
register_schreiben(FIFO_CTRL5, 0)          # FIFO vorerst aus


# Warum der Sensor schon beim Verbinden angeht und nicht erst bei START (Schritt 7):
# Direkt nach dem Einschalten wandert der Nullpunkt des Gyroskops noch ein paar Sekunden.
# So ist er beim Start schon eingeschwungen. Ohne Verbindung schläft der Sensor und
# braucht nur ein paar µA statt etwa 1 mA.
def sensor_an():
    register_schreiben(CTRL1_XL, RATE_BITS[ABTASTRATE] << 4 | G_BITS[BEREICH_G] << 2)
    register_schreiben(CTRL2_G, RATE_BITS[ABTASTRATE] << 4 | DPS_BITS[BEREICH_DPS] << 2)


def sensor_aus():
    register_schreiben(FIFO_CTRL5, 0)
    register_schreiben(CTRL1_XL, 0)
    register_schreiben(CTRL2_G, 0)


def intervall_wuenschen(ms):
    """Verbindungsintervall beim Mac anfragen: beim Messen kurz (Durchsatz), in den Pausen
    lang (spart Strom). Der Mac entscheidet, ein Nein ist kein Fehler."""
    try:
        ble.connections[0].connection_interval = ms
    except Exception:
        pass


sensor_aus()


def fifo_neu_starten():
    register_schreiben(FIFO_CTRL5, 0)      # Modus 000: FIFO aus, das leert ihn
    # Modus 001 = FIFO-Modus: hält an, wenn er voll ist, statt alte Werte zu überschreiben.
    # Beim Überschreiben könnten die Messpunkte beim Lesen verrutschen.
    register_schreiben(FIFO_CTRL5, RATE_BITS[ABTASTRATE] << 3 | 0b001)


# Kleiner Trick (Schritt 8): Puffer einmal anlegen und immer wieder benutzen. In
# CircuitPython kostet jedes neue Objekt Zeit, und der Speicherbereiniger hält das
# Programm sonst kurz an.
status = bytearray(4)
STATUS_ADRESSE = bytes((FIFO_STATUS1,))
DATEN_ADRESSE = bytes((FIFO_DATA,))
KOPF = "<BBIIH"                            # Kopf des Datenpakets: 'D', n, idx, t_us, fifo
KOPF_LAENGE = struct.calcsize(KOPF)        # 12 Byte
paket = bytearray(512)
befehl = bytearray(64)
wegwerfen = bytearray(12)                  # für angefangene Messpunkte am FIFO-Ausgang


def fifo_status():
    """FIFO-Füllstand lesen: Anzahl ungelesener Werte und Position im Muster
    (0 = als Nächstes kommt gx, also der Anfang eines Messpunkts)."""
    i2c.writeto_then_readfrom(IMU, STATUS_ADRESSE, status)
    werte = (status[1] & 0x07) << 8 | status[0]
    muster = (status[3] & 0x03) << 8 | status[2]
    return werte, muster


# Akkuspannung (Schritt 4): Spannungsteiler 1 MΩ / 510 kΩ an VBATT, freigeschaltet mit
# READ_BATT_ENABLE = LOW. Warnung im Seeed-Wiki: nie auf HIGH setzen, solange ein Akku
# dranhängt. Deshalb bleibt der Pin dauerhaft LOW.
akku_freigabe = digitalio.DigitalInOut(board.READ_BATT_ENABLE)
akku_freigabe.direction = digitalio.Direction.OUTPUT
akku_freigabe.value = False
akku_pin = analogio.AnalogIn(board.VBATT)
laden_pin = digitalio.DigitalInOut(board.CHARGE_STATUS)  # Ladeanzeige: LOW = lädt
laden_pin.pull = digitalio.Pull.UP


def akku_text():
    # 32 Werte über gut 30 ms. Beim Funken bricht die Spannung kurz ein, deshalb zählt
    # nur die obere Hälfte. Das kommt der Spannung ohne Last näher.
    werte = []
    for _ in range(32):
        werte.append(akku_pin.value)
        time.sleep(0.001)
    werte.sort()
    mittel = sum(werte[16:]) / 16
    volt = mittel / 65535 * akku_pin.reference_voltage * 1510 / 510
    return "akku,%.3f,%d" % (volt, 0 if laden_pin.value else 1)


# Bluetooth (Schritt 6 und 8): Das Board ist das Peripheral und wirbt mit Name und
# Dienst-UUID, der Mac ist das Central und verbindet sich.
class Kanal(ComplexCharacteristic):
    """Eine einzige Characteristic für beide Richtungen: Daten zum Mac per Notify,
    Befehle vom Mac per Write ohne Antwort.

    Sie wird als PacketBuffer benutzt. Damit wird jedes write() ein ganzes Funkpaket in
    der ausgehandelten Größe (beim Mac meist 182 Byte Nutzdaten). Der fertige UARTService
    aus adafruit_ble schickt nur 20 Byte pro Funkpaket, das ist viel zu wenig.
    Kleine Textpakete können an ein wartendes Datenpaket angehängt werden. Deshalb
    zerlegt der Mac jede Nachricht Paket für Paket.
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
    kanal.write(struct.pack("<BB", 0x54, len(roh)) + roh)   # Textpaket: 0x54 = 'T', Länge, Text


def lies_befehl():
    n = kanal.readinto(befehl)
    return bytes(befehl[:n]).decode().strip().upper() if n else ""


# Hauptschleife (Schritt 7): werben → verbunden → Befehle lesen und messen → Verbindung weg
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
                # START: FIFO leeren und starten, Zähler idx = 0, Einstellungen und Akku an den Mac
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
                # STOP: FIFO aus, Anzahl der Messpunkte an den Mac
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
            if jetzt - t_akku > 10000000000:   # alle 10 s: Akkuspannung senden
                sende_text(akku_text())
                t_akku = jetzt

            # FIFO-Füllstand lesen → k ganze Messpunkte
            werte, muster = fifo_status()
            rest = (6 - muster) % 6              # Werte bis zum Anfang des nächsten Messpunkts
            punkte = max(0, werte - rest) // 6   # k = ganze Messpunkte im FIFO
            if punkte:
                t_daten = jetzt
                idx_neuester, t_neuester = idx + punkte - 1, jetzt

            # FIFO fast voll (ab 1800 Werten) oder 0,25 s nichts gekommen? Dann kam der Funk
            # zu lange nicht hinterher (ein ganz voller FIFO hält an und zeigt 0 Werte).
            # → FIFO neu starten, idx um die verpasste Zeit weiterzählen, damit die Zeitachse
            # am Mac stimmt, und „luecke“ melden.
            if werte >= FIFO_GRENZE or jetzt - t_daten > 250000000:
                fifo_neu_starten()
                jetzt = time.monotonic_ns()
                neu = idx_neuester + 1 + (jetzt - t_neuester) * ABTASTRATE // 1000000000
                sende_text("luecke,%d" % (neu - idx))
                idx = neu
                idx_neuester, t_neuester, t_daten = idx - 1, jetzt, jetzt
                continue

            # Angefangener Messpunkt am Ausgang? Dann den Rest bis zum nächsten Anfang
            # wegwerfen. Das passiert vor allem direkt nach dem Start (auch das Datenblatt
            # sagt: nach dem Umschalten den ersten Wert verwerfen). Den FIFO deshalb neu zu
            # starten hilft nicht: Er fängt oft wieder genauso an, und es kämen nie Daten durch.
            if rest:
                if werte >= rest:
                    i2c.writeto_then_readfrom(IMU, DATEN_ADRESSE, wegwerfen, in_end=2 * rest)
                else:
                    time.sleep(0.001)            # der Rest des Messpunkts ist noch nicht gemessen
                continue

            # Gesendet wird, wenn ein Paket voll ist (beim Mac 14 Messpunkte) oder 0,1 s vorbei
            # sind. Sonst schlafen, bis genug Punkte da sind: weniger Aufwachen, weniger
            # Funkpakete, weniger Strom. Der FIFO fasst 0,8 s, da ist genug Luft.
            if punkte < pro_paket and (punkte == 0 or jetzt - t_gesendet < 100000000):
                time.sleep(max(0.005, (pro_paket - punkte) / ABTASTRATE))
                continue
            n = min(punkte, pro_paket)
            ende = KOPF_LAENGE + 12 * n
            # n Messpunkte in einem I²C-Rutsch direkt hinter den Kopf lesen. Beim Lesen
            # springt die Adresse am FIFO-Ausgang von selbst zurück (am Board geprüft).
            i2c.writeto_then_readfrom(IMU, DATEN_ADRESSE, paket, in_start=KOPF_LAENGE, in_end=ende)
            # Kopf eintragen, dann senden, dann idx += n
            struct.pack_into(KOPF, paket, 0, 0x44, n, idx, (jetzt // 1000) & 0xFFFFFFFF, punkte)
            kanal.write(memoryview(paket)[:ende])  # wartet, falls der Funk noch beschäftigt ist
            idx += n
            t_gesendet = time.monotonic_ns()

    except Exception as fehler:
        # Unerwarteter Fehler: dem Mac melden („fehler“) und die Verbindung trennen. Danach
        # wirbt das Board wieder, und der Mac verbindet sich von selbst neu (Schritt 9).
        try:
            sende_text("fehler," + str(fehler)[:60])
            time.sleep(0.2)
            for verbindung in ble.connections:
                verbindung.disconnect()
        except Exception:
            pass
        time.sleep(1)
    sensor_aus()                                 # Verbindung weg → Sensor aus
