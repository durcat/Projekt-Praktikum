"""Empfang der IMU-Daten vom XIAO (Firmware v3) als Strom von Datenblöcken.

Wird von ble_empfang.py (Aufnahme als CSV) benutzt und ist so gebaut, dass ein
Live-Viewer dieselbe Klasse verwenden kann:

    strom = ImuStrom(odr=833, on_daten=lambda block: ..., on_status=print)
    asyncio.run(strom.laufen())            # blockiert bis strom.stop()

    # oder aus einem GUI-Programm heraus (Matplotlib, Qt ...):
    strom, schlange = starte_im_hintergrund(odr=833)
    block = schlange.get()                 # Block(idx, t, acc, gyr)

Jeder Block enthält die Proben eines BLE-Pakets in SI-Einheiten, Gyro schon um
den beim Start kalibrierten Offset korrigiert. Die Zeit t kommt aus der
Probennummer und der Sensorrate, die laufend gegen die Board-Uhr gemessen wird.
Verlorene Proben erkennt man an Lücken in idx.
"""
import asyncio
import queue
import struct
import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np
from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

GERAETENAME = "XIAO-IMU"
SERVICE_UUID = "5a1b0001-8f2e-4c3d-9a7b-1c2d3e4f5a6b"
KANAL_UUID = "5a1b0002-8f2e-4c3d-9a7b-1c2d3e4f5a6b"

RATEN = (12, 26, 52, 104, 208, 416, 833, 1666)
ACC_BEREICHE = (2, 4, 8, 16)            # ±g
GYRO_BEREICHE = (250, 500, 1000, 2000)  # ±°/s
G = 9.80665
# Auflösung laut Datenblatt LSM6DS3TR-C (mg bzw. m°/s pro Bit)
ACC_MG_PRO_LSB = {2: 0.061, 4: 0.122, 8: 0.244, 16: 0.488}
GYRO_MDPS_PRO_LSB = {250: 8.75, 500: 17.5, 1000: 35.0, 2000: 70.0}

# Am Board gemessen: Der direkt beim Start kalibrierte Gyro-Offset lag um z ~0.007 rad/s
# (0.4 °/s) neben dem Wert, den das Gyro danach in jeder Ruhephase zeigte (über 80 s
# stabil). Der Sensor schwingt nach dem Einschalten offenbar noch ein. Deshalb wartet die
# Kalibrierung, und imu_live.py führt den Offset in Ruhephasen zusätzlich nach.
EINSCHWINGEN_S = 2.0

# Einbaulage des Sensors (seit 19.11.2026 kopfüber, Bauteilseite nach unten).
# Kopfüber = 180° um die x-Achse (die USB-Achse) gedreht: x bleibt, y und z kehren sich um.
# Gyro und Beschleunigung werden direkt nach dem Empfang mit diesen Vorzeichen
# multipliziert, alle Programme rechnen danach wie gewohnt (flach liegend az ≈ +9,8,
# z = oben). Es ist eine echte Drehung (det = +1), das Rechtssystem bleibt erhalten.
# Die Firmware schickt weiter die rohen Sensorwerte, False = Sensor liegt wieder normal.
KOPFUEBER = True
ACHSEN_VORZEICHEN = np.array([1.0, -1.0, -1.0]) if KOPFUEBER else np.ones(3)

KOPF = struct.Struct("<BBHIIH")  # Typ, n, seq, idx, t_us, lvl
TEXT_KOPF = struct.Struct("<BB")


@dataclass
class Block:
    idx: np.ndarray   # (n,)  Probennummer seit Messstart
    t: np.ndarray     # (n,)  Zeit in s seit Aufnahmebeginn
    acc: np.ndarray   # (n,3) m/s^2, Board-Achsen
    gyr: np.ndarray   # (n,3) rad/s, Board-Achsen, Offset abgezogen


def zerlege(data):
    """Eine Notification kann mehrere Pakete enthalten (das Board hängt kleine aneinander)."""
    pakete, i = [], 0
    while i < len(data):
        typ = data[i]
        if typ == 0x44 and i + KOPF.size <= len(data):
            _, n, seq, idx, t_us, lvl = KOPF.unpack_from(data, i)
            ende = i + KOPF.size + 12 * n
            roh = np.frombuffer(data[i + KOPF.size:ende], dtype="<i2").reshape(n, 6)
            pakete.append(("D", seq, idx, t_us, lvl, roh))
            i = ende
        elif typ == 0x54 and i + 2 <= len(data):
            _, laenge = TEXT_KOPF.unpack_from(data, i)
            pakete.append(("T", bytes(data[i + 2:i + 2 + laenge]).decode(errors="replace")))
            i += 2 + laenge
        else:  # unbekannt: Rest verwerfen
            pakete.append(("?", bytes(data[i:])))
            break
    return pakete


class Zeitachse:
    """Misst die echte Sensorrate: Ausgleichsgerade Board-Zeit über Probennummer.

    Der Sensor taktet mit eigenem Oszillator (kann um ein paar Prozent von der
    Nennrate abweichen), die Board-Uhr ist quarzgenau. Laufende Summen statt
    Neuberechnung, damit es auch live billig bleibt.
    """

    def __init__(self, odr_nominal):
        self.odr_nominal = odr_nominal
        self._roh_letzt = None
        self._ueberlauf = 0
        self._x0 = self._y0 = None
        self._x_max = 0
        self._s = np.zeros(5)  # n, Σx, Σy, Σxx, Σxy

    def punkt(self, idx_neueste, t_us):
        if self._roh_letzt is not None and t_us < self._roh_letzt:
            self._ueberlauf += 1 << 32  # µs-Zähler läuft alle 71 min über
        self._roh_letzt = t_us
        t = (t_us + self._ueberlauf) / 1e6
        if self._x0 is None:
            self._x0, self._y0 = idx_neueste, t
        x, y = idx_neueste - self._x0, t - self._y0
        self._x_max = max(self._x_max, x)
        self._s += (1, x, y, x * x, x * y)

    @property
    def odr(self):
        n, sx, sy, sxx, sxy = self._s
        nenner = n * sxx - sx * sx
        if nenner <= 0 or self._x_max < 2 * self.odr_nominal:  # erst nach ~2 s Daten verlässlich
            return float(self.odr_nominal)
        return float(nenner / (n * sxy - sx * sy))


class GyroKalibrierung:
    """Sucht 1 s, in der das Board ruhig liegt, und nimmt den Gyro-Mittelwert als Offset.

    "Ruhig" = Streuung jeder Gyro-Achse unter 0.015 rad/s (≈ 0.9 °/s). Die
    Standardabweichung statt der Spanne, weil die Spanne mit der Abtastrate wächst
    (mehr Proben = mehr Ausreißer im Rauschen), die Streuung nicht nennenswert.
    In der Hand gehalten liegt sie schon deutlich darüber.
    """

    def __init__(self, odr, dauer=1.0, max_streuung=0.015):
        self.noetig = int(odr * dauer)
        self.max_streuung = max_streuung
        self._fenster = deque()
        self._anzahl = 0
        self.streuung = None
        self.acc_mittel = None  # Beschleunigung in der Ruhe = Schwerkraft im Board-System

    def futter(self, gyr, acc):
        self._fenster.append((gyr, acc))
        self._anzahl += len(gyr)
        while self._anzahl - len(self._fenster[0][0]) >= self.noetig:
            self._anzahl -= len(self._fenster.popleft()[0])
        if self._anzahl < self.noetig:
            return None
        alles = np.concatenate([g for g, _ in self._fenster])
        self.streuung = float(alles.std(axis=0).max())
        if self.streuung < self.max_streuung:
            self.acc_mittel = np.concatenate([a for _, a in self._fenster]).mean(axis=0)
            return alles.mean(axis=0)
        return None


class ImuStrom:
    def __init__(self, odr=833, acc_g=16, gyro_dps=2000, kalibrieren=True,
                 on_daten=None, on_status=None, name=GERAETENAME):
        if odr not in RATEN or acc_g not in ACC_BEREICHE or gyro_dps not in GYRO_BEREICHE:
            raise ValueError(f"Rate {RATEN}, Bereiche {ACC_BEREICHE} g / {GYRO_BEREICHE} °/s")
        self.odr, self.acc_g, self.gyro_dps, self.name = odr, acc_g, gyro_dps, name
        self.on_daten = on_daten or (lambda block: None)
        self.on_status = on_status or (lambda text: None)
        # Umrechnung Rohwert -> SI, schon mit den Vorzeichen der Einbaulage (KOPFUEBER)
        self.acc_faktor = ACC_MG_PRO_LSB[acc_g] * 1e-3 * G * ACHSEN_VORZEICHEN
        self.gyro_faktor = np.radians(GYRO_MDPS_PRO_LSB[gyro_dps] * 1e-3) * ACHSEN_VORZEICHEN
        self.kalibrierung = GyroKalibrierung(odr) if kalibrieren else None
        self.gyro_offset = np.zeros(3)
        self.acc_ruhe = None        # mittlere Beschleunigung während der Kalibrierung
        self.zeit = Zeitachse(odr)
        self.idx_start = None       # erste aufgezeichnete Probe (nach der Kalibrierung)
        self.idx_erwartet = None
        self.verloren = 0
        self.ueberlaeufe = 0
        self.proben = 0
        self.pakete = 0
        self.bytes = 0
        self.akku = None            # (Volt, lädt)
        self.start_info = {}
        self.max_roh = np.zeros(6, dtype=int)  # für Übersteuerungs-Warnung
        self._stop = asyncio.Event()
        self._loop = None
        self._idx_versatz = 0
        self._t_letztes_paket = None
        self._t_start = None
        self._client = None

    # --- Steuerung ------------------------------------------------------------
    def stop(self):
        """Darf auch aus einem anderen Thread aufgerufen werden."""
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._stop.set)

    @property
    def aufnahme_laeuft(self):
        return self.idx_start is not None

    @property
    def uebersteuert(self):
        """Achsen, die am Messbereichsende anliegen (dann größeren Bereich wählen)."""
        return [n for n, m in zip(("gx", "gy", "gz", "ax", "ay", "az"), self.max_roh) if m >= 32700]

    def daten_rate(self):
        dauer = time.monotonic() - self._t_start if self._t_start else 0
        return (self.bytes / dauer if dauer else 0.0), (self.pakete / dauer if dauer else 0.0)

    # --- Empfang --------------------------------------------------------------
    def _bei_notification(self, _, data):
        self.bytes += len(data)
        for p in zerlege(data):
            if p[0] == "D":
                self._datenpaket(*p[1:])
            elif p[0] == "T":
                self._text(p[1])

    def _text(self, text):
        art, _, rest = text.partition(",")
        if art == "akku":
            spannung, laedt = rest.split(",")
            self.akku = (float(spannung), laedt == "1")
            return
        if art in ("start", "weiter"):
            self.start_info.update(kv.split("=", 1) for kv in rest.split(",") if "=" in kv)
        if art == "ueberlauf":
            self.ueberlaeufe += 1
        if art == "nicht_gestartet" and self._client:
            # Board wurde während der Messung neu gestartet: neu starten und die
            # Probennummern so verschieben, dass die Zeitachse weiterläuft
            pause = time.monotonic() - (self._t_letztes_paket or time.monotonic())
            self._idx_versatz = (self.idx_erwartet or 0) + int(pause * self.zeit.odr)
            befehl = f"S,{self.odr},{self.acc_g},{self.gyro_dps}".encode()
            asyncio.ensure_future(self._client.write_gatt_char(KANAL_UUID, befehl, response=False))
        self.on_status(text)

    def _datenpaket(self, seq, idx, t_us, lvl, roh):
        idx += self._idx_versatz
        n = len(roh)
        self.pakete += 1
        self._t_letztes_paket = time.monotonic()
        if lvl:
            self.zeit.punkt(idx + lvl - 1, t_us)
        if self.idx_erwartet is not None and idx > self.idx_erwartet and self.aufnahme_laeuft:
            self.verloren += idx - self.idx_erwartet
        self.idx_erwartet = idx + n
        np.maximum(self.max_roh, np.abs(roh.astype(int)).max(axis=0), out=self.max_roh)
        gyr = roh[:, :3] * self.gyro_faktor
        acc = roh[:, 3:] * self.acc_faktor

        if not self.aufnahme_laeuft:
            if self.kalibrierung is not None:
                if idx < EINSCHWINGEN_S * self.odr:
                    return  # Gyro-Offset ändert sich direkt nach dem Einschalten noch
                offset = self.kalibrierung.futter(gyr, acc)
                if offset is None:
                    return
                self.gyro_offset = offset
                self.acc_ruhe = self.kalibrierung.acc_mittel
                self.on_status("gyro_offset_rad_s," + ",".join(f"{w:.5f}" for w in offset))
            self.idx_start = idx + n  # Aufnahme beginnt mit dem nächsten Paket
            return

        indizes = np.arange(idx, idx + n)
        self.proben += n
        self.on_daten(Block(indizes, (indizes - self.idx_start) / self.zeit.odr, acc, gyr - self.gyro_offset))

    async def laufen(self):
        self._loop = asyncio.get_running_loop()
        gestartet = False
        while not self._stop.is_set():
            self.on_status(f"suche,{self.name}")
            try:
                geraet = await BleakScanner.find_device_by_name(self.name, timeout=10)
            except BleakError as e:  # z. B. Bluetooth am PC ausgeschaltet: warten statt abstürzen
                self.on_status(f"bluetooth_aus,{e}")
                await asyncio.sleep(3)
                continue
            if geraet is None:
                self.on_status("nicht_gefunden")
                continue
            getrennt = asyncio.Event()
            try:
                async with BleakClient(geraet, disconnected_callback=lambda _: getrennt.set()) as client:
                    if client.services.get_characteristic(KANAL_UUID) is None:
                        self.on_status("alte_firmware")
                        return
                    self.on_status(f"verbunden,{geraet.address},mtu={client.mtu_size}")
                    self._client = client
                    await client.start_notify(KANAL_UUID, self._bei_notification)
                    if not gestartet:
                        befehl = f"S,{self.odr},{self.acc_g},{self.gyro_dps}"
                        self._t_start = time.monotonic()
                    else:
                        befehl = "W"
                    await client.write_gatt_char(KANAL_UUID, befehl.encode(), response=False)
                    gestartet = True
                    warten = [asyncio.ensure_future(getrennt.wait()), asyncio.ensure_future(self._stop.wait())]
                    await asyncio.wait(warten, return_when=asyncio.FIRST_COMPLETED)
                    for w in warten:
                        w.cancel()
                    if self._stop.is_set() and client.is_connected:
                        await client.write_gatt_char(KANAL_UUID, b"X", response=False)
            except Exception as e:  # Verbindungsfehler: kurz warten, neu versuchen
                self.on_status(f"verbindungsfehler,{e}")
                await asyncio.sleep(1)
            self._client = None
            if not self._stop.is_set():
                self.on_status("getrennt")


class CsvSchreiber:
    """Schreibt Blöcke im CSV-Format, das imu_3d_viewer.py liest.

    Kommentarzeilen (#) für Board-Infos und Offset, am Ende die gemessene Rate,
    aus der der Viewer die Zeitachse neu berechnet.
    """

    FORMAT = ["%.6f", "%d"] + ["%.5f"] * 3 + ["%.6f"] * 3

    def __init__(self, pfad):
        self.pfad = pfad
        self._datei = open(pfad, "w", encoding="utf-8", newline="\n")
        self._kopf = False
        # damit man später weiß, in welchem Achsensystem die Datei steht
        self.kommentar("einbau,kopfueber (y und z gegenueber Sensor umgedreht)" if KOPFUEBER else "einbau,normal")

    def kommentar(self, text):
        self._datei.write(f"# {text}\n")

    def block(self, b):
        if not self._kopf:
            self._datei.write("t_s,idx,ax,ay,az,gx,gy,gz\n")
            self._kopf = True
        np.savetxt(self._datei, np.column_stack([b.t, b.idx, b.acc, b.gyr]), fmt=self.FORMAT, delimiter=",")

    def schliessen(self, strom):
        self.kommentar(f"odr_gemessen_hz,{strom.zeit.odr:.4f}")
        self.kommentar(f"verloren,{strom.verloren}")
        self._datei.close()


# Ruhespannung einer LiPo-Zelle -> Ladestand (typische Kennlinie, Akku 250 mAh).
# Nur ein Richtwert: die Kurve ist zwischen 3.7 und 3.9 V sehr flach.
LIPO_KURVE = [(3.27, 0), (3.61, 5), (3.69, 10), (3.71, 15), (3.73, 20), (3.75, 25), (3.77, 30),
              (3.79, 35), (3.80, 40), (3.82, 45), (3.84, 50), (3.85, 55), (3.87, 60), (3.91, 65),
              (3.95, 70), (3.98, 75), (4.02, 80), (4.08, 85), (4.11, 90), (4.15, 95), (4.20, 100)]


def akku_text(spannung, laedt):
    volt, prozent = zip(*LIPO_KURVE)
    text = f"Akku: {spannung:.2f} V  ~{np.interp(spannung, volt, prozent):.0f} %"
    if spannung > 4.3:
        text += "  (kein Akku angeschlossen? Wert stammt vom USB-Laderegler)"
    elif laedt:
        text += "  (lädt gerade über USB, Wert liegt dabei zu hoch)"
    return text


def starte_im_hintergrund(**kwargs):
    """Startet den Empfang in einem eigenen Thread. Blöcke landen in einer Queue.

    Für GUI-Programme, deren Hauptschleife nicht asyncio ist (z. B. Matplotlib).
    """
    schlange = queue.Queue()
    status = queue.Queue()
    strom = ImuStrom(on_daten=schlange.put, on_status=status.put, **kwargs)
    thread = threading.Thread(target=lambda: asyncio.run(strom.laufen()), daemon=True)
    thread.start()
    strom.status_schlange = status
    strom.thread = thread
    return strom, schlange
