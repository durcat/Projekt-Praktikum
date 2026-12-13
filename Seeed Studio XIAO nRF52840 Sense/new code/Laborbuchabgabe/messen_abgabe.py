"""messen_abgabe.py: Messprogramm für den Wackelstein (läuft auf dem Mac).

Gehört zum Laborbucheintrag „Datenaufnahme für den Wackelstein“. Die Angaben
„Schritt 1“ bis „Schritt 10“ in den Kommentaren beziehen sich auf diesen Eintrag.

Aufgabe: die Verbindung zum Board halten, die Pakete empfangen und pro Messung eine
CSV-Datei schreiben (Schritt 2). Bedient wird es über eine Eingabezeile im Terminal
(CLI, Schritt 10). Start per Doppelklick auf messen.command, dann diese Befehle:

    -k -csv messung1          Kiko misst (Eisenstab 20 mm)  -> messung1_kiko_20mm.csv
    -j -15 -csv messung1      Janosch misst, Eisenstab 15 mm -> messung1_janosch_15mm.csv
    end                       Messung beenden und speichern
    abbruch                   laufende Messung verwerfen
    akku                      Akkustand des Boards
    hilfe                     alle Befehle
    exit                      Programm beenden

Ablauf einer Messung: messen.command starten → -k -csv messung1 → Stein ruhig liegen
lassen, bis „Kalibriert“ kommt (dabei werden der Nullpunkt des Gyroskops und die
Senkrechte bestimmt) → andrehen → end. Die CSV landet im Unterordner messungen/.

Das Board schickt nur Rohwerte. Erst bei end setzt dieses Programm alles zusammen:
Zeitachse → Umrechnung in SI → Kalibrierung → Lage, Winkel und Position (stein.py) → CSV.
"""
import asyncio
import datetime
import re
import struct
import time
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from bleak import BleakClient, BleakScanner           # Bluetooth am Mac (Schritt 6)
from prompt_toolkit import PromptSession                 # Eingabezeile für die CLI (Schritt 10)
from prompt_toolkit.patch_stdout import patch_stdout
from scipy.spatial.transform import Rotation

import stein

MESSORDNER = Path(__file__).resolve().parent / "messungen"
STAND = "26.11.2026, speichert alles ab dem Startbefehl"   # Version des Messprogramms, steht beim Start und in jeder CSV

DIENST_UUID = "6e57a001-1c4b-4d2e-9f3a-5b8c7d2e1f40"   # muss in code.py und messen.py gleich sein (Schritt 8)
KANAL_UUID = "6e57a002-1c4b-4d2e-9f3a-5b8c7d2e1f40"
GERAETENAME = "Wackelstein"

# Wer misst (Schritt 10): Kürzel -> (Name, Länge des Eisenstabs in mm). None = muss angegeben werden.
PERSONEN = {"k": ("kiko", 20.0), "j": ("janosch", None)}

# Kalibrierung: In Ruhe bestimme ich den Nullpunkt des Gyroskops und die Senkrechte.
KALIBRIER_S = 1.0      # so lange muss der Stein einmal ruhig liegen (für den Gyro-Nullpunkt reicht das)
ANLAUF_S = 0.3         # die ersten Werte nach dem Start nicht zum Kalibrieren nehmen
GRENZE_GYRO = 0.015    # rad/s, so ruhig muss das Gyroskop beim Kalibrieren sein (wie im alten Code)
GRENZE_BESCHL = 0.15   # m/s², ebenso der Betrag der Beschleunigung

# Umrechnung der Rohwerte (Schritt 5): Empfindlichkeit aus dem Datenblatt LSM6DS3TR-C,
# mg bzw. m°/s pro Bit, je nach Messbereich
MG_PRO_BIT = {2: 0.061, 4: 0.122, 8: 0.244, 16: 0.488}
MDPS_PRO_BIT = {250: 8.75, 500: 17.5, 1000: 35.0, 2000: 70.0}
G_NORM = 9.80665       # auf diese Fallbeschleunigung beziehen sich die mg

# Einbau: Das Board liegt kopfüber im Stein (Bauteilseite nach unten), also um seine
# lange Achse (x, Richtung USB-Buchse) um 180° gedreht. Dabei kehren sich y und z um.
KOPFUEBER = np.array([1.0, -1.0, -1.0])

HILFE = """Befehle:
  -k -csv NAME           Messung starten, Kiko (Eisenstab 20 mm)
  -j -LÄNGE -csv NAME    Messung starten, Janosch, z. B. -j -15 -csv messung1
  end                    Messung beenden und speichern
  abbruch                laufende Messung verwerfen
  akku                   Akkustand anzeigen
  hilfe                  diese Übersicht
  exit                   Programm beenden"""

EINFACHE_BEFEHLE = {"end": "end", "ende": "end", "stop": "end", "abbruch": "abbruch",
                    "abbrechen": "abbruch", "akku": "akku", "hilfe": "hilfe", "help": "hilfe",
                    "h": "hilfe", "?": "hilfe", "exit": "exit", "quit": "exit", "beenden": "exit"}

# Akkustand (Schritt 3): Ruhespannung einer LiPo-Zelle -> Ladestand (typische Kennlinie, nur ein Richtwert)
LIPO_KURVE = [(3.27, 0), (3.61, 5), (3.69, 10), (3.71, 15), (3.73, 20), (3.75, 25), (3.77, 30),
              (3.79, 35), (3.80, 40), (3.82, 45), (3.84, 50), (3.85, 55), (3.87, 60), (3.91, 65),
              (3.95, 70), (3.98, 75), (4.02, 80), (4.08, 85), (4.11, 90), (4.15, 95), (4.20, 100)]

KOPF = struct.Struct("<BBIIH")   # Kopf des Datenpakets: 'D', n, idx, t_us, fifo (12 Byte, Schritt 8)


def zerlege(daten):
    """Zerlegt eine Funknachricht Paket für Paket (Schritt 8). Eine Nachricht kann mehrere
    Pakete enthalten, weil kleine Textpakete an ein wartendes Datenpaket angehängt werden."""
    pakete, i = [], 0
    while i < len(daten):
        if daten[i] == 0x44 and i + KOPF.size <= len(daten):            # 'D'
            _, n, idx, t_us, fifo = KOPF.unpack_from(daten, i)
            ende = i + KOPF.size + 12 * n
            if ende > len(daten):
                break
            werte = np.frombuffer(bytes(daten[i + KOPF.size:ende]), dtype="<i2").reshape(n, 6)
            pakete.append(("D", idx, t_us, fifo, werte))
            i = ende
        elif daten[i] == 0x54 and i + 2 <= len(daten):                   # 'T'
            laenge = daten[i + 1]
            pakete.append(("T", bytes(daten[i + 2:i + 2 + laenge]).decode(errors="replace")))
            i += 2 + laenge
        else:
            break   # unbekannter Inhalt, Rest verwerfen
    return pakete


def einbau_korrektur(schwerkraft):
    """Einbaukorrektur: kleinste Drehung, die die in Ruhe gemessene Senkrechte auf die z-Achse des Steins legt.

    Damit ist es egal, ob das Board leicht schief in der Tasche sitzt. Annahme: Bei der
    Kalibrierung liegt der Stein ruhig in seiner Ruhelage auf einer waagrechten Platte.
    Die Drehung um die Senkrechte (wohin die lange Achse zeigt) bleibt unberührt.
    """
    g = schwerkraft / np.linalg.norm(schwerkraft)
    achse = np.cross(g, [0.0, 0.0, 1.0])
    s = np.linalg.norm(achse)
    if s < 1e-9:
        return Rotation.identity() if g[2] > 0 else Rotation.from_rotvec([np.pi, 0.0, 0.0])
    return Rotation.from_rotvec(achse / s * np.arctan2(s, g[2]))


def akku_text(volt, laedt):
    spannungen, prozente = zip(*LIPO_KURVE)
    text = f"Akku {volt:.2f} V (etwa {np.interp(volt, spannungen, prozente):.0f} %)"
    if volt > 4.3:
        text += ", kein Akku dran? Der Wert kommt dann vom USB-Laderegler"
    elif laedt:
        text += ", lädt gerade über USB (der Wert liegt dabei zu hoch)"
    elif volt < 3.7:
        # Unter etwa 3,7 V bricht die Spannung beim Funken ein, dann kann der Datenstrom
        # abreißen. Außerdem ist die Kennlinie dort flach, die Prozente springen stark.
        text += ". Bitte laden, so leer bricht die Spannung beim Funken ein"
    return text


class Messung:
    """Sammelt die Pakete einer Messung und macht bei end die CSV daraus (Schritt 8)."""

    def __init__(self, name, person, stab_mm, pfad, board_info):
        self.name, self.person, self.stab_mm, self.pfad = name, person, stab_mm, pfad
        self.info = board_info
        self.rate = float(board_info["rate"])
        self.acc_faktor = MG_PRO_BIT[int(board_info["g"])] * 1e-3 * G_NORM * KOPFUEBER
        self.gyro_faktor = np.radians(MDPS_PRO_BIT[int(board_info["dps"])] * 1e-3) * KOPFUEBER
        self.beginn = datetime.datetime.now()
        self.t_start = time.monotonic()
        self.nummern = []      # Nummern idx bis idx + n - 1, je Paket ein Array
        self.rohwerte = []     # Rohwerte, je Paket ein Array (n, 6)
        self.zeitmarken = []   # Zeitmarken (idx + fifo - 1, t_us): neuester Messpunkt im FIFO und Board-Zeit in µs
        self.anzahl = 0
        self.luecken = 0
        self.kalibrierung = None
        self.akku = None
        self.t_daten = time.monotonic()   # wann zuletzt Messwerte ankamen
        self.board_gezaehlt = None        # so viele Messpunkte hat das Board laut STOP gemessen

    def datenpaket(self, idx, t_us, fifo, werte):
        # Pro Datenpaket merken: Nummern, Rohwerte und Zeitmarke
        n = len(werte)
        self.nummern.append(np.arange(idx, idx + n))
        self.rohwerte.append(werte)
        self.anzahl += n
        self.t_daten = time.monotonic()
        if fifo:
            self.zeitmarken.append((idx + fifo - 1, t_us))

    def umrechnen(self, roh):
        """Rohwerte → Beschleunigung in m/s² und Drehrate in rad/s (Schritt 5), y und z schon umgedreht (kopfüber)."""
        return roh[:, 3:] * self.acc_faktor, roh[:, :3] * self.gyro_faktor

    def letzte_werte(self, anzahl):
        """Die letzten Messpunkte in SI-Einheiten (für Kalibrierung und Anzeige)."""
        bloecke, summe = [], 0
        for block in reversed(self.rohwerte):
            bloecke.append(block)
            summe += len(block)
            if summe >= anzahl:
                break
        roh = np.concatenate(bloecke[::-1])[-anzahl:] if bloecke else np.zeros((0, 6))
        return self.umrechnen(roh)

    def kalibrieren(self):
        """Live-Kalibrierung (Schritt 9): Prüft, ob der Stein in der letzten Sekunde ruhig lag.
        Wenn ja, werden der Nullpunkt des Gyroskops und die Senkrechte gemerkt. True, sobald
        kalibriert ist."""
        if self.kalibrierung is not None:
            return True
        noetig = int(KALIBRIER_S * self.rate)
        if self.anzahl < noetig + ANLAUF_S * self.rate:
            sekunden = time.monotonic() - self.t_start
            self.warum = (f"Vom Board sind erst {self.anzahl} Messpunkte angekommen, nach {sekunden:.0f} s "
                          f"wären es etwa {int(sekunden * self.rate)}. Die Messwerte kommen nicht durch.")
            return False
        acc, w = self.letzte_werte(noetig)
        # In Ruhe streut das Gyroskop um etwa 0,003 rad/s und der Betrag der Beschleunigung
        # um etwa 0,03 m/s² (an alten Messungen nachgesehen). Die Grenzen lassen Luft dafür.
        gyro, beschl = w.std(axis=0).max(), np.linalg.norm(acc, axis=1).std()
        if gyro < GRENZE_GYRO and beschl < GRENZE_BESCHL:
            self.kalibrierung = {"start": self.anzahl - noetig, "gyro_offset": w.mean(axis=0),
                                 "schwerkraft": acc.mean(axis=0)}
            return True
        self.warum = (f"Der Stein liegt noch nicht ruhig: Gyroskop streut um {gyro:.4f} rad/s "
                      f"(erlaubt {GRENZE_GYRO}), Beschleunigung um {beschl:.3f} m/s² (erlaubt {GRENZE_BESCHL}).")
        return False

    def zeitachse(self, nummern):
        """Zeit jedes Messpunkts in s und die echte Messrate (Schritt 8).

        Der Sensor hat einen eigenen Taktgeber und ist nicht quarzgenau (gut 1 % neben der
        Nennrate), die Uhr des Boards dagegen schon. Deshalb lege ich eine Ausgleichsgerade
        durch alle Zeitmarken (Board-Zeit über Messpunktnummer). Die Steigung ist die echte
        Zeit pro Messpunkt.
        """
        if len(self.zeitmarken) >= 20:
            marke, t_us = np.array(self.zeitmarken, dtype=float).T
            # Der µs-Zähler des Boards läuft nach 71,6 min über
            t_us += 2.0 ** 32 * np.concatenate([[0], np.cumsum(np.diff(t_us) < -2.0 ** 31)])
            if marke.max() - marke.min() > self.rate:      # mindestens etwa 1 s Daten
                # Nach einer Funklücke zählt das Board die Nummer nur geschätzt weiter. Deshalb
                # bekommt jedes lückenlose Stück einen eigenen Zeitnullpunkt, die Rate ist für alle gleich.
                grenzen = nummern[1:][np.diff(nummern) > 1]      # erste Nummer nach jeder Lücke
                stueck_marke = np.searchsorted(grenzen, marke, side="right")
                matrix = np.zeros((len(marke), len(grenzen) + 2))
                matrix[np.arange(len(marke)), stueck_marke] = 1
                matrix[:, -1] = marke - nummern[0]
                loesung = np.linalg.lstsq(matrix, t_us / 1e6, rcond=None)[0]
                nullpunkte, steigung = loesung[:-1], loesung[-1]
                for s in range(1, len(nullpunkte)):              # Stück ohne Zeitmarke: Schätzung des Boards
                    if not np.any(stueck_marke == s):
                        nullpunkte[s] = nullpunkte[s - 1]
                zeit = nullpunkte[np.searchsorted(grenzen, nummern, side="right")] + (nummern - nummern[0]) * steigung
                return zeit - zeit[0], 1 / steigung
        return (nummern - nummern[0]) / self.rate, self.rate

    def ruhefenster(self, acc, w):
        """Sucht in der ganzen Messung die erste Ruhephase von KALIBRIER_S Länge (in Schritten
        von 0,1 s). Gibt (erster Index, ruhig genug?) zurück. Gibt es keine, die ruhigste."""
        n = int(KALIBRIER_S * self.rate)
        schritt = max(1, int(0.1 * self.rate))
        betrag = np.linalg.norm(acc, axis=1)
        bester, beste_unruhe = 0, np.inf
        for i in range(int(ANLAUF_S * self.rate), len(w) - n + 1, schritt):
            gyro, beschl = w[i:i + n].std(axis=0).max(), betrag[i:i + n].std()
            if gyro < GRENZE_GYRO and beschl < GRENZE_BESCHL:
                return i, True
            if gyro / GRENZE_GYRO + beschl / GRENZE_BESCHL < beste_unruhe:
                bester, beste_unruhe = i, gyro / GRENZE_GYRO + beschl / GRENZE_BESCHL
        return bester, False

    def auswerten_und_speichern(self, notiz=""):
        """Erst bei end alles zusammensetzen (Schritt 8): Zeitachse → Umrechnung in SI →
        Kalibrierung → Lage, Winkel und Position (stein.py) → CSV.
        Gibt eine kurze Zusammenfassung fürs Terminal zurück.

        Gespeichert wird alles ab START. Bezug für Gyro-Nullpunkt, Senkrechte, Winkel und
        Position ist die erste Ruhephase. Wurde der Stein schon davor angedreht, wird die
        Lage von dort aus rückwärts gerechnet, es geht also nichts verloren."""
        nummern = np.concatenate(self.nummern)
        zeit, rate = self.zeitachse(nummern)
        acc, w = self.umrechnen(np.concatenate(self.rohwerte))
        i_ruhe, ruhig = self.ruhefenster(acc, w)
        fenster = slice(i_ruhe, i_ruhe + int(KALIBRIER_S * self.rate))
        gyro_offset, schwerkraft = w[fenster].mean(axis=0), acc[fenster].mean(axis=0)
        w = w - gyro_offset

        # Einbaukorrektur: Achsen so drehen, dass die Senkrechte in Ruhe genau die z-Achse des Steins ist
        einbau = einbau_korrektur(schwerkraft)
        acc, w = einbau.apply(acc), einbau.apply(w)
        neigung = np.degrees(einbau.magnitude())

        modell = stein.stein_fuer(self.stab_mm)
        ruhe = stein.ruhephasen(zeit, acc, w)
        ruhe[fenster] = True
        lage = stein.lage_um_bezug(zeit, acc, w, ruhe, i_ruhe)
        kipp, roll, dreh, u = stein.winkel(lage)
        dreh = dreh - dreh[i_ruhe]
        spin = np.sum(u * w, axis=1)
        weg = stein.position_berechnen(modell, zeit, lage, u, w)
        weg = weg - weg[i_ruhe]                      # Position 0 = Ort in der Ruhephase

        verloren = int(nummern[-1] - nummern[0] + 1 - len(nummern))
        akku = f"{self.akku[0]:.3f}" if self.akku else "unbekannt"
        # Kopfzeilen mit # (Schritt 3): welcher Versuch, Messrate, Datenqualität, Kalibrierung, Akku
        kopf = [
            "Wackelstein-Messung (messen.py)",
            f"stand,{STAND}",
            f"name,{self.name}",
            f"person,{self.person}",
            f"eisenstab_mm,{self.stab_mm:g}",
            f"datum,{self.beginn:%Y-%m-%d %H:%M:%S}",
            f"board,{self.info.get('version', '?')}",
            f"rate_nominal_hz,{self.rate:g}",
            f"rate_gemessen_hz,{rate:.4f}",
            f"bereich_g,{self.info['g']}",
            f"bereich_dps,{self.info['dps']}",
            f"messwerte,{len(zeit)}",
            f"verloren,{verloren}",
            f"kalibrierung_von_s,{zeit[fenster.start]:.3f}",
            f"kalibrierung_bis_s,{zeit[min(fenster.stop, len(zeit) - 1)]:.3f}",
            f"kalibrierung_ruhig,{'ja' if ruhig else 'nein'}",
            "gyro_offset_rad_s," + ",".join(f"{x:.5f}" for x in gyro_offset),
            f"einbau_korrektur_grad,{neigung:.2f}",
            f"akku_v,{akku}",
            f"modell,{modell.quelle}",
            "achsen,Körpersystem des Steins: x lange Achse (+x Spitze gegenüber der USB-Buchse), "
            "y quer, z nach oben; Bezug für Winkel und Position ist die Lage in der Ruhephase der Kalibrierung",
        ]
        if notiz:
            kopf.append(f"notiz,{notiz}")
        # Eine Zeile pro Messpunkt, Spalten in SI-Einheiten, die Einheit steht im Namen (Schritt 2)
        tabelle = pd.DataFrame({
            "t_s": zeit,
            "ax_m_s2": acc[:, 0], "ay_m_s2": acc[:, 1], "az_m_s2": acc[:, 2],
            "wx_rad_s": w[:, 0], "wy_rad_s": w[:, 1], "wz_rad_s": w[:, 2],
            "kipp_grad": np.degrees(kipp), "roll_grad": np.degrees(roll), "dreh_grad": np.degrees(dreh),
            "spin_rad_s": spin,
            "x_mm": weg[:, 0] * 1e3, "y_mm": weg[:, 1] * 1e3,
        })
        stellen = {"t_s": 5, "ax_m_s2": 4, "ay_m_s2": 4, "az_m_s2": 4, "wx_rad_s": 5, "wy_rad_s": 5,
                   "wz_rad_s": 5, "kipp_grad": 4, "roll_grad": 4, "dreh_grad": 3, "spin_rad_s": 5,
                   "x_mm": 3, "y_mm": 3}
        self.pfad.parent.mkdir(exist_ok=True)
        with open(self.pfad, "w", encoding="utf-8", newline="") as datei:
            for zeile in kopf:
                datei.write(f"# {zeile}\n")
            tabelle.round(stellen).to_csv(datei, index=False, lineterminator="\n")

        # kurze Zusammenfassung fürs Terminal
        breite = max(1, min(int(rate / 2), len(spin)))
        glatt = np.convolve(spin, np.ones(breite) / breite, mode="same")   # über 0,5 s gemittelt
        umkehr = glatt.max() > 0.3 and glatt.min() < -0.3
        drehrate = np.linalg.norm(w, axis=1)
        dauer_echt = time.monotonic() - self.t_start
        zeilen = [f"Gespeichert: messungen/{self.pfad.name}",
                  f"  {zeit[-1]:.1f} s, {len(zeit)} Messwerte, Messrate {rate:.1f} Hz, verloren {verloren}",
                  f"  Ruhephase für die Kalibrierung bei {zeit[fenster.start]:.1f} s"
                  + ("" if ruhig else " (!! nicht ganz ruhig, Gyro-Nullpunkt unsicher)")]
        fehlt = (self.board_gezaehlt or 0) - (nummern[-1] + 1)
        if fehlt > 0.02 * len(nummern) or zeit[-1] < 0.8 * dauer_echt - 1:
            zeilen.append(f"  !! Die Messung lief {dauer_echt:.0f} s, Daten kamen aber nur für {zeit[-1]:.1f} s an"
                          + (f" (das Board hat {self.board_gezaehlt} Messpunkte gemessen)" if self.board_gezaehlt else "")
                          + ". Der Datenstrom ist abgerissen: Akku laden, näher an den Mac.")
        if drehrate[:i_ruhe].max(initial=0) > 0.5:
            zeilen.append("  Der Stein wurde schon vor der Ruhephase bewegt, das ist rückwärts mitgerechnet.")
        if drehrate.max() < 0.5:
            zeilen.append(f"  !! Der Stein hat sich nicht bewegt (größte Drehrate {drehrate.max():.2f} rad/s).")
        zeilen += [
                  f"  Spin zwischen {glatt.min():+.2f} und {glatt.max():+.2f} rad/s, "
                  f"{'Vorzeichenwechsel: der Stein hat umgekehrt' if umkehr else 'kein Vorzeichenwechsel'}",
                  f"  Kippwinkel bis {np.degrees(np.abs(kipp)).max():.1f}°, Rollwinkel bis "
                  f"{np.degrees(np.abs(roll)).max():.1f}°, Position bis "
                  f"{np.linalg.norm(weg[:, :2], axis=1).max() * 1e3:.0f} mm von der Ruhelage"]
        if neigung > 8:
            zeilen.append(f"  Hinweis: In Ruhe war der Sensor um {neigung:.1f}° gegen die Senkrechte "
                          f"geneigt. Sitzt das Board schief, oder lag der Stein schräg?")
        if self.akku:
            zeilen.append("  " + akku_text(*self.akku))
        return "\n".join(zeilen)

    def rohdaten_speichern(self):
        """Notfall (Schritt 2): Stürzt die Umrechnung ab, werden die Rohdaten unverändert als …_roh.csv gesichert."""
        pfad = self.pfad.with_name(self.pfad.stem + "_roh.csv")
        nummern, roh = np.concatenate(self.nummern), np.concatenate(self.rohwerte)
        with open(pfad, "w", encoding="utf-8", newline="") as datei:
            datei.write(f"# Rohdaten, board {self.info}\n")
            pd.DataFrame({"idx": nummern, "gx": roh[:, 0], "gy": roh[:, 1], "gz": roh[:, 2],
                          "ax": roh[:, 3], "ay": roh[:, 4], "az": roh[:, 5]}).to_csv(
                datei, index=False, lineterminator="\n")
        return pfad


class Board:
    """Verbindung zum Board (Schritt 9): suchen, verbinden, Befehle schicken, Pakete empfangen."""

    def __init__(self):
        self.loop = asyncio.get_running_loop()
        self.client = None
        self.getrennt = asyncio.Event()
        self.messung = None
        self.akku = None
        self.ende = False
        self._antworten = {}     # erwartete Antwort -> Future
        self._geplant = None     # (name, person, stab, pfad) bis das Board den Start bestätigt

    @property
    def verbunden(self):
        return self.client is not None and self.client.is_connected

    async def verbindung_halten(self):
        """Hintergrundaufgabe 1 (Schritt 10): Board suchen, verbinden, nach einem Abbruch neu verbinden."""
        print("Suche das Board ...")
        hinweis = False
        while not self.ende:
            try:
                geraet = await BleakScanner.find_device_by_filter(ist_wackelstein, timeout=8)
            except Exception as fehler:   # z. B. Bluetooth am Mac aus
                print(f"Bluetooth nicht bereit ({fehler}). Ist Bluetooth an? Neuer Versuch ...")
                await asyncio.sleep(3)
                continue
            if geraet is None:
                if not hinweis:
                    print("Board nicht gefunden. Ist es eingeschaltet, der Akku geladen und der neue "
                          "Board-Code drauf? Ich suche weiter ...")
                    hinweis = True
                continue
            self.getrennt.clear()
            client = BleakClient(geraet, disconnected_callback=self._bei_trennung)
            try:
                await client.connect()
                await client.start_notify(KANAL_UUID, self._bei_nachricht)
            except Exception as fehler:
                print(f"Verbinden hat nicht geklappt ({fehler}), neuer Versuch ...")
                try:
                    await client.disconnect()
                except Exception:
                    pass
                await asyncio.sleep(1)
                continue
            self.client = client
            hinweis = False
            try:   # gleich den Akkustand zeigen; antwortet das Board nicht, läuft noch alter Code
                print("Verbunden mit dem Board. " + akku_text(*await self.anfrage("AKKU", "akku")))
            except Exception:
                print("Verbunden, aber das Board antwortet nicht. Läuft der neue Board-Code?")
            print("Bereit, z. B.:  -k -csv messung1")
            await self.getrennt.wait()
            self.client = None
            if not self.ende:
                print("Verbindung zum Board verloren, suche neu ...")

    def _bei_trennung(self, _client):
        self.loop.call_soon_threadsafe(self._getrennt)

    def _getrennt(self):
        self.getrennt.set()
        if self.messung is not None:
            messung, self.messung = self.messung, None
            print("!! Verbindung während der Messung verloren. Speichere, was bis jetzt da ist.")
            asyncio.ensure_future(self.speichern(messung, "abgebrochen, Verbindung verloren"))

    def _bei_nachricht(self, _sender, daten):
        # Callback von start_notify: jede Funknachricht Paket für Paket zerlegen
        for paket in zerlege(daten):
            if paket[0] == "D":
                if self.messung is not None:
                    self.messung.datenpaket(*paket[1:])
            else:
                self._text(paket[1])

    def _text(self, text):
        art, _, rest = text.partition(",")
        if art == "start":
            info = dict(teil.split("=", 1) for teil in rest.split(",") if "=" in teil)
            if self._geplant is not None:
                # gleich hier anlegen, damit schon die ersten Datenpakete ankommen
                self.messung = Messung(*self._geplant, info)
                self._geplant = None
            self._antwort("start", info)
        elif art == "stop":
            self._antwort("stop", int(rest))
        elif art == "akku":
            volt, laedt = rest.split(",")
            self.akku = (float(volt), laedt == "1")
            if self.messung is not None:
                self.messung.akku = self.akku
            self._antwort("akku", self.akku)
        elif art == "luecke":
            if self.messung is not None:
                self.messung.luecken += int(rest)
            if int(rest) > 0:
                print(f"!! Funk kam nicht hinterher, {rest} Messwerte fehlen (die Zeitachse bleibt richtig).")
        elif art == "fehler":
            print(f"!! Fehler auf dem Board: {rest}")
        else:
            print(f"Board meldet: {text}")

    def _antwort(self, art, wert):
        warten = self._antworten.pop(art, None)
        if warten is not None and not warten.done():
            warten.set_result(wert)

    async def anfrage(self, befehl, antwort, timeout=3.0):
        """Befehl schicken und auf das passende Textpaket warten (3 s Timeout). So merke ich,
        wenn das Board nicht antwortet, z. B. weil noch alter Code drauf ist."""
        warten = self.loop.create_future()
        self._antworten[antwort] = warten
        await self.client.write_gatt_char(KANAL_UUID, befehl.encode(), response=False)
        return await asyncio.wait_for(warten, timeout)

    async def messung_starten(self, name, person, stab_mm):
        pfad = freier_dateiname(name, person, stab_mm)
        self._geplant = (name, person, stab_mm, pfad)
        try:
            info = await self.anfrage("START", "start")
        except asyncio.TimeoutError:
            self._geplant = None
            print("Das Board antwortet nicht auf START. Läuft der neue Board-Code?")
            return
        modell = stein.stein_fuer(stab_mm)
        print(f"Messung '{name}' ({person}, Eisenstab {stab_mm:g} mm, {info.get('rate')} Hz) "
              f"-> messungen/{pfad.name}")
        if modell.quelle != "Fusion-Tabelle":
            print(f"  Hinweis: Für {stab_mm:g} mm gibt es keinen Fusion-Eintrag, "
                  f"der Trägheitstensor wird aus den Zylindermaßen berechnet.")
        print(f"Kalibrierung: Stein jetzt etwa {KALIBRIER_S:g} s ruhig liegen lassen ...")

    async def messung_beenden(self, speichern=True):
        messung = self.messung
        try:
            messung.board_gezaehlt = await self.anfrage("STOP", "stop")
        except asyncio.TimeoutError:
            print("Das Board hat das Ende nicht bestätigt, ich nehme, was angekommen ist.")
        self.messung = None
        if speichern:
            await self.speichern(messung)
        else:
            print("Messung verworfen.")

    async def speichern(self, messung, notiz=""):
        if messung.anzahl < (KALIBRIER_S + ANLAUF_S + 0.5) * messung.rate:
            print("Nicht gespeichert: Die Messung ist zu kurz, es kamen nur "
                  f"{messung.anzahl} Messpunkte an.")
            return
        print("Rechne Lage, Spin und Position und speichere ...")
        try:
            text = await asyncio.to_thread(messung.auswerten_und_speichern, notiz)
        except Exception as fehler:
            pfad = messung.rohdaten_speichern()
            text = (f"!! Beim Auswerten ging etwas schief ({type(fehler).__name__}: {fehler}).\n"
                    f"   Die Rohdaten sind gesichert in messungen/{pfad.name}")
        print(text)
        print("Bereit für die nächste Messung.")

    async def anzeige(self):
        """Hintergrundaufgabe 2 (Schritt 10): Kalibrierung überwachen und während der Messung
        alle 2 s Spin, Wackeln, Messwerte und verlorene Werte zeigen."""
        letzte_ausgabe = 0.0
        while not self.ende:
            await asyncio.sleep(0.25)
            m = self.messung
            if m is None:
                continue
            jetzt = time.monotonic()
            if m.kalibrierung is None:
                if m.kalibrieren():
                    k = m.kalibrierung
                    neigung = np.degrees(einbau_korrektur(k["schwerkraft"]).magnitude())
                    print(f"Kalibriert (Gyro-Nullpunkt {np.abs(k['gyro_offset']).max():.3f} rad/s, "
                          f"Sensor in Ruhe um {neigung:.1f}° geneigt). Jetzt den Stein andrehen! "
                          f"Beenden mit: end")
                    letzte_ausgabe = jetzt
                elif jetzt - m.t_start > 6 and jetzt - letzte_ausgabe > 4:
                    print(getattr(m, "warum", "Warte auf Messwerte vom Board ..."))
                    letzte_ausgabe = jetzt
                continue
            stille = jetzt - m.t_daten
            if stille > 1.0:
                if jetzt - letzte_ausgabe >= 2:
                    print(f"!! Seit {stille:.0f} s kommen keine Messwerte mehr vom Board "
                          f"(angekommen: {m.anzahl}). Akku leer oder Funk gestört?")
                    letzte_ausgabe = jetzt
                continue
            if jetzt - letzte_ausgabe >= 2:
                _, w = m.letzte_werte(int(m.rate / 10))
                w = w - m.kalibrierung["gyro_offset"]
                sekunden = (m.anzahl - m.kalibrierung["start"]) / m.rate
                print(f"  {sekunden:6.1f} s   Spin {w[:, 2].mean():+6.2f} rad/s   "
                      f"Wackeln {np.linalg.norm(w[:, :2], axis=1).mean():5.2f} rad/s   "
                      f"{m.anzahl} Messwerte   verloren {m.luecken}")
                letzte_ausgabe = jetzt


def ist_wackelstein(geraet, werbung):
    uuids = [uuid.lower() for uuid in werbung.service_uuids]
    return DIENST_UUID in uuids or werbung.local_name == GERAETENAME


def freier_dateiname(name, person, stab_mm):
    """Dateiname sagt, welcher Versuch (Schritt 2): messungen/<name>_<person>_<länge>mm.csv.
    Nie überschreiben: Gibt es die Datei schon, kommt _2, _3 ... dazu."""
    stamm = f"{name}_{person}_{stab_mm:g}mm"
    pfad = MESSORDNER / f"{stamm}.csv"
    nummer = 2
    while pfad.exists():
        pfad = MESSORDNER / f"{stamm}_{nummer}.csv"
        nummer += 1
    return pfad


def lies_befehl(zeile):
    """Zerlegt eine Eingabe der CLI (Schritt 10) und prüft sie. Gibt (art, daten) zurück,
    z. B. ("start", (name, person, länge))."""
    teile = zeile.split()
    if not teile:
        return "leer", None
    wort = teile[0].lower().lstrip("-")
    if len(teile) == 1 and wort in EINFACHE_BEFEHLE:
        return EINFACHE_BEFEHLE[wort], None

    person = stab = name = None
    i = 0
    while i < len(teile):
        teil = teile[i].lower()
        zahl = re.fullmatch(r"-(\d+(?:[.,]\d+)?)(?:mm)?", teil)
        if teil.startswith("-") and teil.lstrip("-") in ("k", "kiko", "j", "janosch"):
            neu = PERSONEN[teil.lstrip("-")[0]]
            if person not in (None, neu):
                return "fehler", "Bitte nur eine Person angeben: -k oder -j"
            person = neu
        elif zahl:
            stab = float(zahl.group(1).replace(",", "."))
        elif teil == "-csv":
            # alles bis zur nächsten Option gehört zum Namen: "-csv lauf 3" wird lauf_3
            ende = i + 1
            while ende < len(teile) and not teile[ende].startswith("-"):
                ende += 1
            if ende == i + 1:
                return "fehler", "Nach -csv fehlt der Name der Messung, z. B. -csv messung1"
            name = "_".join(teile[i + 1:ende])
            i = ende - 1
        else:
            return "fehler", f"Das verstehe ich nicht: {teile[i]}   (hilfe zeigt alle Befehle)"
        i += 1

    if person is None:
        return "fehler", "Wer misst? -k für Kiko oder -j -LÄNGE für Janosch, z. B. -j -15 -csv messung1"
    wer, standard = person
    stab = stab if stab is not None else standard
    if stab is None:
        return "fehler", "Bei -j bitte die Länge des Eisenstabs in mm angeben, z. B. -j -15 -csv messung1"
    if not 1 <= stab <= 60:
        return "fehler", f"{stab:g} mm als Länge des Eisenstabs ist nicht plausibel (1 bis 60 mm)"
    if name is None:
        return "fehler", "Bitte einen Namen für die Datei angeben: -csv NAME"
    # Umlaute ausschreiben, alles andere Ungewöhnliche durch _ ersetzen (sichere Dateinamen)
    umlaute = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})
    name = unicodedata.normalize("NFC", name.removesuffix(".csv")).translate(umlaute)
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")
    if not name:
        return "fehler", "Der Name darf nur Buchstaben, Ziffern, - und _ enthalten"
    return "start", (name, wer, stab)


async def befehl_ausfuehren(board, zeile):
    """Führt eine Eingabe aus. Gibt False zurück, wenn das Programm enden soll."""
    art, daten = lies_befehl(zeile)
    if art == "leer":
        return True
    if art == "fehler":
        print(daten)
        return True
    if art == "hilfe":
        print(HILFE)
        return True
    if art == "exit":
        if board.messung is not None and board.verbunden:
            print("Es läuft noch eine Messung, die speichere ich vorher.")
            await board.messung_beenden()
        return False
    if not board.verbunden:
        print("Das Board ist (noch) nicht verbunden, bitte kurz warten.")
        return True
    try:
        if art == "akku":
            print(akku_text(*await board.anfrage("AKKU", "akku")))
        elif art == "start":
            if board.messung is not None:
                print("Es läuft schon eine Messung. Erst mit end beenden (oder abbruch).")
            else:
                await board.messung_starten(*daten)
        elif art in ("end", "abbruch"):
            if board.messung is None:
                print("Es läuft keine Messung.")
            else:
                await board.messung_beenden(speichern=(art == "end"))
    except asyncio.TimeoutError:
        print("Keine Antwort vom Board.")
    except Exception as fehler:
        print(f"Das hat nicht geklappt: {fehler}")
    return True


async def main():
    board = Board()
    hintergrund = [asyncio.ensure_future(board.verbindung_halten()),
                   asyncio.ensure_future(board.anzeige())]
    # CLI (Schritt 10): Ein normales input() würde die ganze asyncio-Schleife blockieren, und
    # während ich tippe, kämen keine Pakete an. prompt_async() wartet asynchron auf die Eingabe,
    # und patch_stdout() sorgt dafür, dass Statusmeldungen die Eingabezeile nicht zerreißen.
    sitzung = PromptSession()
    print(f"Wackelstein-Messprogramm (Stand {STAND})\n" + HILFE + "\n")
    with patch_stdout():
        while True:
            try:
                zeile = await sitzung.prompt_async("> ")
            except (EOFError, KeyboardInterrupt):
                zeile = "exit"
            if not await befehl_ausfuehren(board, zeile):
                break
    board.ende = True
    for aufgabe in hintergrund:
        aufgabe.cancel()
    if board.client is not None:
        try:
            await board.client.disconnect()
        except Exception:
            pass
    print("Tschüss.")


if __name__ == "__main__":
    asyncio.run(main())
