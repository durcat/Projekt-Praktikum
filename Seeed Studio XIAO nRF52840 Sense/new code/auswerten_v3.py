"""Auswertung der Wackelstein-Messungen, Version 3 (Stand 10.12.2026).

auswerten.py und auswerten_v2.py liegen unverändert daneben. Version 3 rechnet genau wie
Version 2 und hat dazu einen Schalter für die Schwerpunkt-Korrektur (Hebelarm-Korrektur):

    SCHWERPUNKT_KORREKTUR = True    Beschleunigung auf den Schwerpunkt umgerechnet
    SCHWERPUNKT_KORREKTUR = False   Beschleunigung wie gemessen, am Ort des Sensors (wie Version 2)

Der Beschleunigungssensor sitzt nicht im Schwerpunkt. Beim Schaukeln und Drehen misst er
deshalb zusätzlich α × r + ω × (ω × r) (r = Hebelarm vom Schwerpunkt zum Sensor). Die
Korrektur selbst steht in schwerpunkt_korrektur.py, dort ist auch die Physik erklärt.

Mit True kommt dazu:
  * Bild 1 (b) zeigt die Beschleunigung im Schwerpunkt, die Werte am Sensor grau dahinter,
  * Bild 9: Beschleunigung am Sensor, im Schwerpunkt und aus der Rollbedingung, wie groß die
    beiden Korrekturanteile sind und wie viel Haftreibung der Stein laut Messung braucht,
  * der Hebelarm wird aus jeder Messung zusätzlich geschätzt (kleinste Quadrate), und im
    Gesamtbericht steht er für alle Messungen nebeneinander (hebelarm.png).

Damit man beides vergleichen kann, landen die Ergebnisse in getrennten Ordnern:
    auswertung_v3/mit_schwerpunktkorrektur/     wenn SCHWERPUNKT_KORREKTUR = True
    auswertung_v3/ohne_schwerpunktkorrektur/    wenn SCHWERPUNKT_KORREKTUR = False
Jedes Bild und jeder Bericht sagt in der Fußzeile, ob korrigiert wurde.

Start per Doppelklick auf auswerten_v3.command (Windows: auswerten_v3.bat). Im Terminal:
    ./auswerten_v3.command               nur neue oder geänderte Messungen
    ./auswerten_v3.command messung1      nur Messungen, deren Dateiname so beginnt
    ./auswerten_v3.command --alle        alles neu auswerten
    ./auswerten_v3.command --ohne        einmal ohne Korrektur, egal was unten eingestellt ist
    ./auswerten_v3.command --mit         einmal mit Korrektur, egal was unten eingestellt ist

Ergebnisse (<ziel> = einer der beiden Ordner oben):
    <ziel>/<messung>/0_bericht.pdf                      Bericht mit Erklärungen
    <ziel>/<messung>/1_rohdaten.png ... 8_position.png   (jeweils auch als PDF)
    <ziel>/<messung>/9_schwerpunkt.png                  nur mit Korrektur
    <ziel>/<messung>/ergebnis.txt, ergebnis.json         alle Zahlen
    <ziel>/zusammenfassung.csv                           eine Zeile pro Messung
    <ziel>/umkehrzeiten.png, abweichungen.png            über alle Messungen
    <ziel>/hebelarm.png                                  nur mit Korrektur
    <ziel>/gesamtbericht.pdf                             Bericht über alle Messungen

Welcher Stein zu einer Messung gehört, steht im Dateinamen: messung1_kiko_20mm.csv
heißt Eisenstab 20 mm. Masse, Schwerpunkt und Trägheitstensor kommen dann aus stein.py.

Die Physik folgt Garcia & Hubbard (1988), wie in der Ausarbeitung (Einlage 2):
Spin n = u·w, Rollbedingung v = r × w (Gl. 6), Bewegungsgleichungen (Gl. 3, 8a),
Schwingungsenergie E_0 = E - ½ I_3 n² (Gl. 43), Spinmodell (Gl. 44, 45),
Umkehrzeit (Gl. 46'), mittleres Drehmoment = K E_0 (Gl. 41), Rutschgrenze (Gl. 22)
und das Fehlermaß ε_rms (Gl. 54).
"""
import dataclasses
import json
import locale
import os
import re
import subprocess
import sys
import textwrap
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")   # nur Dateien schreiben, keine Fenster
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from scipy.integrate import solve_ivp
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, uniform_filter1d
from scipy.optimize import curve_fit
from scipy.signal import butter, hilbert, savgol_filter, sosfiltfilt, spectrogram, welch

import bericht
import bericht_v3
import schwerpunkt_korrektur
import stein

# ---------------------------------------------------------------------------------------------
# Schwerpunkt-Korrektur (neu in Version 3). Hier umschalten, dann neu auswerten.
# ---------------------------------------------------------------------------------------------
SCHWERPUNKT_KORREKTUR = True     # True: Beschleunigung im Schwerpunkt, False: wie gemessen (Version 2)

# Hebelarm r = Ort des Sensors minus Schwerpunkt, im Körpersystem des Steins, in mm:
#   x lange Achse (+x zur Spitze gegenüber der USB-Buchse), y quer, z nach oben.
# Der Schwerpunkt liegt laut Fusion bei (0; 0; z_S), z_S = -5,6 mm beim 20-mm-Stab (stein.py).
# Möglich sind:
#   (x, y, z)     fester Wert, z. B. mit dem Messschieber nachgemessen (Mitte des IMU-Chips)
#   "geschaetzt"  aus jeder Messung selbst geschätzt (kleinste Quadrate, siehe
#                 schwerpunkt_korrektur.py); unsicher bei Messungen mit wenig Bewegung
#   "modell"      die Annahme aus stein.py (SENSOR_MM = Mitte der Tasche), (0; 0; -2,5) mm
# Voreingestellt ist das Mittel der Schätzungen aus 20 Messungen vom 26.11. und 03.12.2026 (am
# 10.12. mit "geschaetzt" ausgewertet). Sie streuen von Messung zu Messung in x um etwa ±1,8 mm,
# in y und z um etwa ±0,5 mm. Der Gesamtbericht zeigt die Schätzung für jede Messung; nach dem
# Nachmessen mit dem Messschieber den gemessenen Wert hier eintragen.
HEBELARM_MM = (-3.2, 5.5, -1.2)

ORDNER = Path(__file__).resolve().parent
MESSORDNER = ORDNER / "messungen"
AUSWERTORDNER_V3 = ORDNER / "auswertung_v3"   # die älteren Versionen schreiben nach auswertung/ und auswertung_v2/


def ziel_ordner(korrektur):
    """Getrennte Ordner mit und ohne Korrektur, damit man beide nebeneinander vergleichen kann."""
    return AUSWERTORDNER_V3 / ("mit_schwerpunktkorrektur" if korrektur else "ohne_schwerpunktkorrektur")


AUSWERTORDNER = ziel_ordner(SCHWERPUNKT_KORREKTUR)   # main() stellt das bei --mit / --ohne um

REIBUNG_ANGENOMMEN = 0.3   # Haftreibungskoeffizient PLA auf Glas, nur angenommen (bitte messen)
GLAETTUNG_S = 0.25         # Breite des Gauß-Fensters für "über die Schwingungen gemittelte" Größen.
                           # Dämpft die Rollschwingung (gut 2 Hz) auf unter 1 %, die Kippschwingung ganz.
AMPLITUDEN_GRAD = np.array([0.3, 1, 2, 3, 4, 6, 8, 10])   # für K abhängig von der Amplitude
HOCHGEHOBEN_GRAD = 45      # stärker geneigt war der Stein nicht mehr auf dem Tisch, sondern in der Hand

# Farben: jede Größe behält ihre Farbe in allen Bildern
FARBE = {"kipp": "#2a78d6", "roll": "#eb6834", "spin": "#1baf7a",
         "rot": "#6250d6", "trans": "#eda100", "pot": "#e34948",
         "text": "#0b0b0b", "grau": "#52514e", "hell": "#a9a8a3", "gitter": "#e6e5e1"}

plt.rcParams.update({
    "font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9, "legend.fontsize": 8,
    "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "figure.titlesize": 11,
    "text.color": FARBE["text"], "axes.labelcolor": FARBE["text"], "axes.edgecolor": FARBE["grau"],
    "xtick.color": FARBE["grau"], "ytick.color": FARBE["grau"],
    "axes.grid": True, "grid.color": FARBE["gitter"], "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 1.2,
    "legend.frameon": False, "savefig.dpi": 200, "pdf.fonttype": 42,
})
KOMMA = False   # Dezimalkomma an den Achsen, wenn das System die deutsche Einstellung kennt
for _name in ("de_DE.UTF-8", "de_DE", "German_Germany.1252"):   # Mac/Linux, dann Windows
    try:
        locale.setlocale(locale.LC_NUMERIC, _name)
        KOMMA = True
        break
    except locale.Error:
        pass
plt.rcParams["axes.formatter.use_locale"] = KOMMA

# Die Bilder einer Messung: Nummer -> (Dateiname, Titel, Höhe in Zoll). Breite wie im Bericht.
BILDBREITE = bericht.BREITE
BILDER = {1: ("1_rohdaten", "Rohdaten: alle 6 Achsen des Sensors", 4.7),
          2: ("2_winkel", "Lage des Steins: Kippen, Rollen, Drehen und Spin", 6.6),
          3: ("3_umkehrzeit", "Umkehrzeit: Spin um die Senkrechte", 7.0),
          4: ("4_spinmodell", "Energie zwischen Spin und Schwingung (Gl. 41 und 43)", 6.4),
          5: ("5_energie", "Energien und Rollbedingung", 6.4),
          6: ("6_moden", "Moden: Kipp- und Rollschwingung", 6.4),
          7: ("7_simulation", "Vergleich mit den Bewegungsgleichungen (Gl. 8a, ohne Verluste)", 6.9),
          8: ("8_position", "Position des Sensors auf dem Tisch (aus der Rollbedingung)", 4.3),
          # neu in Version 3, nur mit SCHWERPUNKT_KORREKTUR = True
          9: ("9_schwerpunkt", "Schwerpunkt-Korrektur: Beschleunigung am Sensor und im Schwerpunkt", 7.6)}


def z(wert, format=".2f"):
    """Zahl für Beschriftungen und Texte, mit Dezimalkomma."""
    text = f"{wert:{format}}"
    return text.replace(".", ",") if KOMMA else text


# Laden

def kopf_lesen(pfad):
    """Die Zeilen '# schlüssel,wert' am Anfang der CSV als dict."""
    meta = {}
    with open(pfad, encoding="utf-8") as datei:
        for zeile in datei:
            if not zeile.startswith("#"):
                break
            schluessel, _, wert = zeile[1:].strip().partition(",")
            meta[schluessel] = wert
    return meta


def aus_dateiname(pfad):
    """Person und Länge des Eisenstabs aus dem Dateinamen, messung1_kiko_20mm -> ("kiko", 20.0)."""
    treffer = re.search(r"_(kiko|janosch)_(\d+(?:\.\d+)?)mm", pfad.stem, re.IGNORECASE)
    return (treffer.group(1).lower(), float(treffer.group(2))) if treffer else (None, None)


def messung_laden(pfad):
    meta = kopf_lesen(pfad)
    tabelle = pd.read_csv(pfad, comment="#")
    person, stab = aus_dateiname(pfad)
    if stab is None:   # Datei umbenannt? Dann gelten die Angaben im Kopf der CSV
        person, stab = meta.get("person", "unbekannt"), float(meta.get("eisenstab_mm", 20))
        print(f"  Im Dateinamen steht keine Stablänge, nehme {z(stab, 'g')} mm aus dem Dateikopf.")
    t = tabelle["t_s"].to_numpy()
    rate = float(meta.get("rate_gemessen_hz", (len(t) - 1) / (t[-1] - t[0])))
    spalten = ["ax_m_s2", "ay_m_s2", "az_m_s2", "wx_rad_s", "wy_rad_s", "wz_rad_s",
               "kipp_grad", "roll_grad", "dreh_grad", "spin_rad_s", "x_mm", "y_mm"]
    werte = tabelle[spalten].to_numpy()
    luecken = int(np.sum(np.diff(t) > 1.5 / rate))
    if luecken:   # Funklücken: alles auf ein gleichmäßiges Zeitraster bringen
        t_neu = np.arange(0, t[-1], 1 / rate)
        werte = np.column_stack([np.interp(t_neu, t, spalte) for spalte in werte.T])
        t = t_neu

    # Wurde der Stein hochgehoben, bevor "end" kam? Beim Wackeln auf dem Tisch bleibt die Neigung
    # weit unter HOCHGEHOBEN_GRAD, in der Hand nicht. Dann wird nur bis kurz vor dem Hochheben ausgewertet.
    # Ruhephase der Kalibrierung (ältere Dateien: die ersten kalibrierung_s Sekunden)
    kal_von = float(meta.get("kalibrierung_von_s", 0.0))
    kal_bis = float(meta.get("kalibrierung_bis_s", meta.get("kalibrierung_s", 2.0)))
    neigung = np.degrees(np.arccos(stein.senkrechte_aus_winkeln(np.radians(werte[:, 6]),
                                                                np.radians(werte[:, 7]))[:, 2]))
    hoch = np.flatnonzero((t > kal_bis) & (neigung > HOCHGEHOBEN_GRAD))
    hochgehoben = None
    if len(hoch):
        flach = np.flatnonzero(neigung[:hoch[0]] < 10)   # zuletzt noch flach auf dem Tisch
        ende = max(2, (flach[-1] if len(flach) else hoch[0]) - int(0.2 * rate))
        hochgehoben = float(t[hoch[0]])
        t, werte = t[:ende], werte[:ende]
        print(f"  Der Stein wurde bei {z(hochgehoben, '.1f')} s hochgehoben, ausgewertet wird bis {z(t[-1], '.1f')} s.")

    modell = stein.stein_fuer(stab)
    d = {"pfad": pfad, "name": pfad.stem, "meta": meta, "person": person, "stab": stab,
         "rate": rate, "t": t, "acc": werte[:, 0:3], "w": werte[:, 3:6],
         "kipp": np.radians(werte[:, 6]), "roll": np.radians(werte[:, 7]),
         "dreh": np.radians(werte[:, 8]), "spin": werte[:, 9], "pos": werte[:, 10:12],
         "luecken": luecken, "kalibrierung": (kal_von, kal_bis), "hochgehoben_s": hochgehoben,
         "stein": modell}
    d["u"] = stein.senkrechte_aus_winkeln(d["kipp"], d["roll"])
    datum = meta.get("datum", "")[:16]
    I1, I2, I3 = modell.hauptmomente * 1e7
    d["kopf"] = [   # für ergebnis.txt
        f"{d['name']} · {person.capitalize()} · Eisenstab {z(stab, 'g')} mm" + (f" · {datum}" if datum else ""),
        f"$M$ = {z(modell.masse * 1e3, '.1f')} g · $a$ = {z(modell.a * 1e3)} mm · Kielwinkel "
        f"{z(modell.kielwinkel_grad, '+.2f')}° · Messrate {z(rate, '.1f')} Hz",
        f"$I_1/I_2/I_3$ = {z(I1, '.1f')} / {z(I2, '.1f')} / {z(I3, '.1f')} g cm² · "
        rf"$\rho_x$ = {z(modell.rho_x * 1e3, '.0f')} mm · $\rho_y$ = {z(modell.rho_y * 1e3, '.1f')} mm",
    ]
    if hochgehoben:
        d["kopf"].append(f"ausgewertet bis {z(t[-1], '.1f')} s, bei {z(hochgehoben, '.1f')} s wurde der Stein hochgehoben")
    # für die Fußzeile der einzelnen Bilder (neu in Version 2: statt fünf Titelzeilen)
    d["info"] = (f"{d['name']} · {person.capitalize()} · Eisenstab {z(stab, 'g')} mm"
                 + (f" · {datum}" if datum else "") + f" · Messrate {z(rate, '.1f')} Hz"
                 + (f" · ausgewertet bis {z(t[-1], '.1f')} s (danach hochgehoben)" if hochgehoben else "")
                 + f"\nModell: M = {z(modell.masse * 1e3, '.1f')} g, a = {z(modell.a * 1e3)} mm, Kielwinkel "
                 f"{z(modell.kielwinkel_grad, '+.2f')}°, I₁/I₂/I₃ = {z(I1, '.1f')}/{z(I2, '.1f')}/{z(I3, '.1f')} g·cm², "
                 f"ρ_x = {z(modell.rho_x * 1e3, '.0f')} mm, ρ_y = {z(modell.rho_y * 1e3, '.1f')} mm")
    return d


# Rechnen

def glaetten(x, rate, breite_s=GLAETTUNG_S):
    """Mittelt über die Schwingungen: Gauß-Fenster, ohne Zeitverschiebung und ohne Überschwingen
    (ein gewöhnlicher Tiefpass schießt am Spin-Maximum über und verfälscht dort n_i)."""
    return gaussian_filter1d(x, breite_s * rate, axis=0, mode="nearest")


def einhuellende(x, rate, f):
    """Amplitude einer Schwingung um die Frequenz f (Bandpass, dann Hilbert-Transformation)."""
    sos = butter(2, [0.65 * f, 1.35 * f], btype="bandpass", fs=rate, output="sos")
    return np.abs(hilbert(sosfiltfilt(sos, x - np.mean(x))))


def nulldurchgang(t, s, k):
    """Zeit, zu der s zwischen den Messpunkten k und k+1 durch null geht (linear interpoliert)."""
    if s[k + 1] == s[k]:
        return t[k]
    return t[k] - s[k] * (t[k + 1] - t[k]) / (s[k + 1] - s[k])


def ereignisse(d):
    """Wann der Stein losgelassen wurde (t0), wann er umkehrt (t_r) und welche Art Messung es ist:
    "Umkehr" (angedreht, Spin wechselt das Vorzeichen), "keine Umkehr" (angedreht, ohne
    Vorzeichenwechsel) oder "Anstoß" (ohne Spin angestoßen, der Spin baut sich selbst auf)."""
    t, s, n, rate = d["t"], d["spin_glatt"], d["spin"], d["rate"]
    e = {"art": "keine Bewegung", "umkehrungen": []}
    bewegt = np.flatnonzero(np.linalg.norm(d["w"], axis=1) > 0.5)   # auch vor der Ruhephase
    if len(bewegt) == 0 or t[-1] - t[bewegt[0]] < 1.0:
        return e
    i_bew = bewegt[0]

    # Abschnitte, in denen der gemittelte Spin deutlich positiv oder negativ ist. Das Rauschen
    # des gemittelten Spins liegt unter 0,01 rad/s, 0,1 rad/s ist also sicher echte Drehung.
    schwelle = max(0.1, 0.1 * np.abs(s[i_bew:]).max())
    zeichen = np.where(s > schwelle, 1, np.where(s < -schwelle, -1, 0))
    abschnitte = []   # [Vorzeichen, erster Index, letzter Index]
    for i in np.flatnonzero(zeichen[i_bew:]) + i_bew:
        if abschnitte and abschnitte[-1][0] == zeichen[i]:
            abschnitte[-1][2] = i
        else:
            abschnitte.append([zeichen[i], i, i])
    if not abschnitte:
        e.update(art="kein Spin", i0=i_bew, t0=t[i_bew], i_bew=i_bew)
        return e

    # Angedreht: Der Spin erreicht kurz nach Bewegungsbeginn sein Maximum, das ist das
    # Loslassen. Sonst wurde der Stein angestoßen und der Spin baut sich langsam auf.
    erster = abschnitte[0]
    i_max = erster[1] + int(np.argmax(np.abs(s[erster[1]:erster[2] + 1])))
    angedreht = t[i_max] - t[i_bew] < 1.5
    if angedreht:
        # Das gemittelte Maximum liegt etwas zu spät, weil der Spin von Hand schnell steigt
        # und danach langsam fällt. Deshalb das Maximum im kaum geglätteten Spin suchen.
        fein = np.sign(s[i_max]) * glaetten(n, rate, 0.04)
        von, bis = max(i_bew, i_max - int(0.6 * rate)), min(len(t), i_max + int(0.3 * rate))
        i0 = von + int(np.argmax(fein[von:bis]))
        nah = von + np.flatnonzero(fein[von:bis] >= 0.99 * fein[i0])
        dt0 = 0.5 * (t[nah[-1]] - t[nah[0]]) + 1 / rate   # wie flach das Maximum ist
        n_i = np.sign(s[i_max]) * fein[i0]
    else:
        i0, dt0, n_i = i_bew, 0.05, s[i_bew]
    e.update(i0=i0, t0=t[i0], dt0=dt0, n_i=n_i, i_bew=i_bew, i_max=i_max)

    for alt, neu in zip(abschnitte, abschnitte[1:]):
        bereich = np.arange(alt[2], neu[1] + 1)
        wechsel = bereich[:-1][np.sign(s[bereich[:-1]]) != np.sign(s[bereich[1:]])]
        k = wechsel[-1] if len(wechsel) else alt[2]
        t_r = nulldurchgang(t, s, k)
        # Unsicherheit: über welche Zeit der ungeglättete Spin um t_r hin und her wechselt
        roh = (t[:-1] > t_r - 1) & (t[:-1] < t_r + 1) & (np.sign(n[:-1]) != np.sign(n[1:]))
        roh_t = t[:-1][roh]
        dt_r = 0.5 * (roh_t.max() - roh_t.min()) if len(roh_t) > 1 else 1 / rate
        i_nach = neu[1] + int(np.argmax(np.abs(s[neu[1]:neu[2] + 1])))
        e["umkehrungen"].append({"t_r": t_r, "dt_r": dt_r, "i_r": k, "i_nach": i_nach,
                                 "t_nach": t[i_nach], "n_nach": s[i_nach]})

    if not angedreht:
        # Angepasst wird nur der Anstieg bis zur Hälfte des größten Spins. Danach bestimmt
        # die Reibung den Verlauf, und die kommt im Spinmodell nicht vor.
        halb = i0 + int(np.argmax(np.abs(s[i0:i_max + 1]) >= 0.5 * abs(s[i_max])))
        e.update(art="Anstoß", fit=(i0, min(i_max, max(halb, i0 + int(rate)))))
    elif e["umkehrungen"]:
        erste = e["umkehrungen"][0]
        dauer = erste["t_r"] - t[i0]
        # Das Spinmodell kennt keine Verluste. Nach der Umkehr bremst die Reibung den Spin immer
        # stärker, deshalb wird es nur bis kurz nach der Umkehr angepasst.
        ende = min(erste["i_nach"], erste["i_r"] + int(0.3 * dauer * rate))
        e.update(art="Umkehr", fit=(i0, ende), umkehrzeit=dauer,
                 umkehrzeit_fehler=float(np.hypot(dt0, erste["dt_r"])))
    else:
        e["art"] = "keine Umkehr"
        halb = np.flatnonzero(np.abs(s[i0:]) < 0.5 * abs(s[i0]))
        if len(halb):
            e["halbwertszeit"] = t[i0 + halb[0]] - t[i0]
    return e


def startenergie(d, e, E):
    """Gesamt- und Schwingungsenergie direkt nach dem Loslassen, gemittelt über 0,5 s."""
    j = slice(e["i0"], e["i0"] + int(0.5 * d["rate"]))
    return float(np.mean(E["E_ges"][j])), float(np.mean(E["E_0"][j]))


def spinmodell_anpassen(d, e, E):
    """Passt das Spinmodell Gl. (45) an den gemessenen Spin an.

    n0 steht nach Gl. (43) für die gesamte Energie, ½ I_3 n0² = E. Es wird deshalb aus der
    gemessenen Energie beim Loslassen genommen, mit dem Vorzeichen der Drehrichtung danach.
    Angepasst werden nur K und t_r, daraus folgt der Anteil p der Anfangsenergie im Spin.
    """
    if "fit" not in e:
        return None
    i0, i1 = e["fit"]
    t, n, s = d["t"][i0:i1 + 1], d["spin"][i0:i1 + 1], d["spin_glatt"]
    if len(t) < 0.5 * d["rate"]:
        return None
    E_ges, _ = startenergie(d, e, E)
    n0 = np.sign(s[i1]) * np.sqrt(2 * E_ges / d["stein"].J[2, 2])
    if e["art"] == "Umkehr":
        i_ref, t_r = e["umkehrungen"][0]["i_r"], e["umkehrungen"][0]["t_r"]
    else:
        i_ref, t_r = min(i0 + int(0.2 * d["rate"]), i1), t[0]
    K = 2 * np.gradient(s, d["t"])[i_ref] / n0 ** 2   # die Steigung bei t_r ist K n0² / 2
    try:
        (K, t_r), kov = curve_fit(lambda tt, K, t_r: stein.spinmodell(tt, n0, K, t_r), t, n,
                                  p0=[K, t_r], maxfev=20000)
    except (RuntimeError, ValueError):
        return None
    modell = stein.spinmodell(t, n0, K, t_r)
    return {"n0": n0, "K": K, "t_r": t_r, "fehler": np.sqrt(np.diag(kov)), "t": t, "modell": modell,
            "eps": float(np.linalg.norm(n - modell) / np.linalg.norm(n)),     # Gl. (54)
            "p": (stein.spinmodell(t[0], n0, K, t_r) / n0) ** 2, "umkehrzeit": t_r - t[0]}


def drehmoment_test(d, e, E_glatt):
    """Gl. (41) direkt an den Messdaten: I_3 dn/dt gegen E_0, beide über die Schwingungen
    gemittelt. Die Steigung einer Geraden durch den Ursprung ist K. Die erste halbe Sekunde
    nach dem Loslassen bleibt weg, weil die Mittelung dort noch die Hand mitnimmt.

    Neu in Version 2: zusätzlich eine Gerade mit Achsenabschnitt c. Der Achsenabschnitt ist
    ein Drehmoment, das den Spin unabhängig von der Schwingung bremst (Reibung)."""
    if "fit" not in e:
        return None
    i0, i1 = e["fit"]
    i0 += int(2 * GLAETTUNG_S * d["rate"])
    x = E_glatt["E_0"][i0:i1 + 1]
    y = d["stein"].J[2, 2] * np.gradient(d["spin_glatt"], d["t"])[i0:i1 + 1]
    if len(x) < 10 or np.sum(x * x) == 0:
        return None
    (K_b, c), *_ = np.linalg.lstsq(np.column_stack([x, np.ones_like(x)]), y, rcond=None)
    return {"K": float(np.sum(x * y) / np.sum(x * x)), "K_b": float(K_b), "c": float(c),
            "x": x, "y": y, "t": d["t"][i0:i1 + 1]}


_K_SPEICHER = {}


def theorie_K(modell):
    """K für Kipp- und Rollschwingung aus den Bewegungsgleichungen, für die Amplituden in
    AMPLITUDEN_GRAD (einmal pro Stablänge gerechnet). Spalten: K_kipp, K_roll.

    Gl. (41) und (42) meinen den Grenzwert kleiner Amplituden (erste Zeile). Bei diesem Stein
    hängt K_kipp aber deutlich von der Amplitude ab: Die Unterseite ist lang gestreckt und zum
    Rand hin flacher gekrümmt, bei großem Ausschlag ist die "Kippfeder" also weicher.
    """
    if modell.eisenstab_mm not in _K_SPEICHER:
        _K_SPEICHER[modell.eisenstab_mm] = np.array(
            [stein.drehmomentkonstanten(modell, amplitude) for amplitude in AMPLITUDEN_GRAD])
    return _K_SPEICHER[modell.eisenstab_mm]


def vorhersage(d, e, E, K_theo):
    """Umkehrzeit nach Gl. (46') mit K aus dem Modell (kleine Amplitude) und n0, p aus den
    gemessenen Energien direkt nach dem Loslassen."""
    if e["art"] not in ("Umkehr", "keine Umkehr"):
        return None
    n_i = e["n_i"]
    E_ges, E_0 = startenergie(d, e, E)
    I3 = d["stein"].J[2, 2]
    p = float(np.clip(1 - E_0 / E_ges, 0, 1 - 1e-12))
    # Die Schwingung, deren Drehmoment gegen den Spin wirkt, treibt die Umkehr
    K_kipp, K_roll = K_theo
    mode, K = ("Kippen", K_kipp) if np.sign(K_kipp) == -np.sign(n_i) else ("Rollen", K_roll)
    n0 = -np.sign(n_i) * np.sqrt(2 * E_ges / I3)
    return {"K": K, "mode": mode, "n0": n0, "p": p, "E_ges": E_ges,
            "umkehrzeit": float(stein.umkehrzeit_gh(K, n0, p))}


def umkehrzeit_gemittelt(d, vorh):
    """Neu in Version 2: Gl. (44) über die Schwingungen gemittelt, ohne Verluste, aber mit dem K,
    das zur jeweiligen Amplitude gehört (Tabelle aus theorie_K). Mit konstantem K käme genau
    Gl. (46') heraus. Liegt das Ergebnis nahe an der Simulation, erklärt die Abhängigkeit
    K(Amplitude) den Unterschied zwischen Gl. (46') und Simulation.

        I_3 dn/dt = K(A) E_0,   dE_0/dt = -K(A) n E_0   (Energieerhaltung, Gl. 41 und 43)
        A aus E_0 = ½ M g (ρ - a) A²  (bei größtem Ausschlag steckt alles in der Lageenergie)
    """
    modell = d["stein"]
    I3 = modell.J[2, 2]
    spalte = 0 if vorh["mode"] == "Kippen" else 1
    K_tab = d["K_tabelle"][:, spalte]
    steif = modell.masse * stein.G * ((modell.rho_x if spalte == 0 else modell.rho_y) - modell.a)
    n_start = -np.sign(vorh["n0"]) * np.sqrt(vorh["p"]) * abs(vorh["n0"])
    E0_start = (1 - vorh["p"]) * vorh["E_ges"]
    if E0_start <= 0:
        return None

    def rechts(_, y):
        n, E0 = y
        K = np.interp(np.degrees(np.sqrt(2 * max(E0, 0.0) / steif)), AMPLITUDEN_GRAD, K_tab)
        return [K * E0 / I3, -K * n * E0]

    def null(_, y):
        return y[0]
    null.terminal = True
    loesung = solve_ivp(rechts, (0, 60), [n_start, E0_start], events=null, max_step=0.01, rtol=1e-8)
    return float(loesung.t_events[0][0]) if len(loesung.t_events[0]) else None


def simulation(d, e):
    """Löst die Bewegungsgleichungen (Gl. 8a) ab dem Loslassen mit dem gemessenen Zustand."""
    if e["art"] in ("keine Bewegung", "kein Spin"):
        return None
    i0, rate, t = e["i0"], d["rate"], d["t"]
    dauer = float(np.clip(3 * e.get("umkehrzeit", 5.0), 8, 40))
    i1 = min(len(t) - 1, i0 + int(rate * dauer))
    if i1 - i0 < rate:
        return None
    tt, w, u = stein.simuliere(d["stein"], d["w"][i0], d["u"][i0], t[i0:i1 + 1])
    n = np.sum(u * w, axis=1)
    E = stein.energien(d["stein"], u, w)
    s = glaetten(n, rate)
    wechsel = np.flatnonzero(np.sign(s[:-1]) != np.sign(s[1:]))
    umkehrzeit = nulldurchgang(tt, s, wechsel[0]) - tt[0] if len(wechsel) else None
    # Verglichen wird nur, solange das Modell ohne Verluste passen kann: bei Umkehr und Anstoß
    # über denselben Zeitraum wie beim Spinmodell, ohne Umkehr bis der Spin auf die Hälfte fällt
    if "fit" in e:
        bis = min(len(n), e["fit"][1] - i0 + 1)
    elif "halbwertszeit" in e:
        bis = min(len(n), int(e["halbwertszeit"] * rate) + 1)
    else:
        bis = len(n)
    gemessen = d["spin"][i0:i0 + bis]
    return {"t": tt, "w": w, "u": u, "n": n, "E": E, "umkehrzeit": umkehrzeit, "vergleich_s": bis / rate,
            "eps": float(np.linalg.norm(gemessen - n[:bis]) / np.linalg.norm(gemessen)),   # Gl. (54)
            "drift": float(np.ptp(E["E_ges"]) / np.mean(E["E_ges"]))}


def modalkoordinaten(d):
    """Zerlegt Kipp- und Rollwinkel in die beiden Schwingungsformen des linearen Modells.
    Weil die Hauptachsen um den Kielwinkel gedreht sind, steckt in jedem der beiden Winkel
    auch etwas von der anderen Schwingung. Die Modalkoordinaten trennen das wieder."""
    _, formen = stein.lineare_moden(d["stein"])
    formen = np.diag([1.0, -1.0]) @ formen          # Zeilen (Rollwinkel, Kippwinkel) statt (um x, um y)
    formen = formen / formen[[1, 0], [0, 1]]        # Kippform: Kippanteil 1, Rollform: Rollanteil 1
    kipp_mode, roll_mode = np.linalg.solve(formen, np.vstack([d["roll"], d["kipp"]]))
    return {"kipp": kipp_mode, "roll": roll_mode}


def moden(d, e, f_theo):
    """Frequenzen und Amplituden der Kipp- und der Rollschwingung, Wachstumsrate (Einlage 4)."""
    t, rate = d["t"], d["rate"]
    i0 = e.get("i0", int(d["kalibrierung"][1] * rate))
    eta = modalkoordinaten(d)
    # Frequenz dort messen, wo der Spin klein ist (bei der Umkehr), sonst kurz nach t0
    mitte = e["umkehrungen"][0]["i_r"] if e.get("umkehrungen") else min(len(t) - 1, i0 + int(2 * rate))
    von, bis = max(i0, mitte - int(1.2 * rate)), min(len(t), mitte + int(1.2 * rate))
    m = {"eta": eta}
    for name, f in (("kipp", f_theo[0]), ("roll", f_theo[1])):
        f_mess = np.nan
        x = eta[name][von:bis]
        if len(x) > rate:
            fr, P = welch(x - x.mean(), fs=rate, nperseg=len(x), nfft=16 * len(x))
            band = (fr > 0.5 * f) & (fr < 1.6 * f)
            f_mess = float(fr[band][np.argmax(P[band])])
        huelle = einhuellende(eta[name], rate, f_mess if np.isfinite(f_mess) else f)
        m[name] = {"f_theo": float(f), "f_mess": f_mess, "huelle": huelle}

    # Wachstum A = A0 e^(γt) der Schwingung, die die Umkehr treibt (bzw. Abklingen nach Anstoß)
    if e["art"] in ("Umkehr", "Anstoß", "keine Umkehr"):
        if e["art"] == "Umkehr":
            ende = e["umkehrungen"][0]["i_r"] + int(0.3 * rate)
        elif e["art"] == "Anstoß":
            ende = e["i_max"]
        else:
            ende = i0 + int(5 * rate)
        ende = min(ende, len(t) - 1)
        if ende - i0 > rate:
            if e["art"] == "Umkehr":   # die Schwingung, die am stärksten gewachsen ist
                wer = max(("kipp", "roll"), key=lambda k: m[k]["huelle"][ende] / max(m[k]["huelle"][i0], 1e-9))
            else:                      # die Schwingung, die am Anfang am größten ist
                wer = max(("kipp", "roll"), key=lambda k: m[k]["huelle"][i0])
            A = m[wer]["huelle"]
            von = i0 + int(0.3 * rate)
            bis = von + int(np.argmax(A[von:ende + 1])) if e["art"] == "Umkehr" else ende
            if bis - von > 0.5 * rate:
                gamma, lnA0 = np.polyfit(t[von:bis] - t[i0], np.log(A[von:bis]), 1)
                m["wachstum"] = {"mode": wer, "gamma": float(gamma), "A0": float(np.exp(lnA0)),
                                 "von": t[von], "bis": t[bis]}
            # größte Amplitude jeder Schwingung zwischen t0 und kurz nach der Umkehr, in Grad
            m["amplitude_grad"] = {k: float(np.degrees(m[k]["huelle"][i0:ende + 1].max())) for k in ("kipp", "roll")}
    return m


def zeitfenster(d, e):
    """Neu in Version 2: der Zeitraum, in dem sich der Stein bewegt (etwas davor bis kurz nachdem
    er zur Ruhe gekommen ist). Die Bilder 2 bis 8 zeigen nur diesen Teil."""
    t = d["t"]
    if "i0" not in e:
        return float(t[0]), float(t[-1])
    von = max(float(t[0]), float(t[e.get("i_bew", e["i0"])]) - 0.6)
    bewegt = np.flatnonzero(np.linalg.norm(d["w"], axis=1) > 0.1)
    bis = min(float(t[-1]), float(t[bewegt[-1]]) + 0.8) if len(bewegt) else float(t[-1])
    if e.get("umkehrungen"):
        bis = max(bis, min(float(t[-1]), e["umkehrungen"][0]["t_r"] + 1.0))
    return von, max(bis, von + 2.0)


# Schwerpunkt-Korrektur (neu in Version 3, die Physik steht in schwerpunkt_korrektur.py)

def hebelarm_waehlen(d, schaetzung):
    """Der Hebelarm, mit dem korrigiert wird (in m), und woher er kommt (HEBELARM_MM)."""
    if not isinstance(HEBELARM_MM, str):
        return np.array(HEBELARM_MM, float) / 1e3, "fest eingestellt in auswerten_v3.py"
    if HEBELARM_MM == "geschaetzt":
        if schaetzung:
            return schaetzung["hebelarm"], "aus dieser Messung geschätzt"
        print("  Der Hebelarm lässt sich aus dieser Messung nicht schätzen (zu wenig Bewegung), "
              "nehme die Annahme aus stein.py.")
    elif HEBELARM_MM != "modell":
        print(f"  HEBELARM_MM = {HEBELARM_MM!r} kenne ich nicht, nehme die Annahme aus stein.py.")
    return schwerpunkt_korrektur.hebelarm_aus_modell(d["stein"]), "Annahme aus stein.py (Mitte der Tasche)"


def schwerpunkt_rechnen(d, e):
    """Schätzt den Hebelarm aus der Messung, rechnet die Beschleunigung auf den Schwerpunkt um und
    vergleicht sie mit der Rollbedingung. Danach steht in d["acc"] die Beschleunigung im
    Schwerpunkt, die gemessene am Sensor in d["acc_sensor"]."""
    t, rate = d["t"], d["rate"]
    kal = (t >= d["kalibrierung"][0]) & (t <= d["kalibrierung"][1])
    g = float(np.linalg.norm(d["acc"][kal], axis=1).mean()) if kal.sum() > 10 else stein.G
    # Der Stein rollt frei ab 0,3 s nach dem Loslassen (dann ist die Hand weg), solange er sich bewegt
    auswahl = np.zeros(len(t), bool)
    if "i0" in e:
        bewegt = np.flatnonzero(np.linalg.norm(d["w"], axis=1) > 0.3)
        von = e["i0"] + int(0.3 * rate)
        if len(bewegt) and bewegt[-1] > von:
            auswahl[von:bewegt[-1]] = True
    sk = schwerpunkt_korrektur
    schaetzung = sk.hebelarm_schaetzen(d["stein"], d["acc"], d["w"], d["u"], rate, auswahl, g)
    r, quelle = hebelarm_waehlen(d, schaetzung)
    korr = sk.korrigieren(d["acc"], d["w"], rate, r)
    vergleich = sk.abweichung_rollbedingung(d["stein"], d["acc"], d["w"], d["u"], rate, auswahl, r, g)
    bester = (sk.abweichung_rollbedingung(d["stein"], d["acc"], d["w"], d["u"], rate, auswahl,
                                          schaetzung["hebelarm"], g)["mit"] if schaetzung else None)
    # Kraftverhältnis am Auflagepunkt (Kontaktkraft = M f im Schwerpunkt), gemessen und aus der Rollbedingung
    mu = {name: sk.kraftverhaeltnis(vergleich[f], d["u"]) for name, f in
          (("S", "f_S"), ("P", "f_P"), ("roll", "f_roll"))}
    d["acc_sensor"], d["acc"] = d["acc"], korr["acc_S"]
    return {**korr, **vergleich, "hebelarm": r, "quelle": quelle, "schaetzung": schaetzung, "g": g,
            "auswahl": auswahl, "rest_bester": bester, "mu": mu}


def schwerpunkt_kennzahlen(k, d, sk):
    """Die Zahlen zur Schwerpunkt-Korrektur für Bericht, Prüfungen und ergebnis.json."""
    k["sk_an"] = sk is not None
    if sk is None:
        return
    rate, j = d["rate"], sk["auswahl"]
    k.update(r_mm=[float(x) for x in 1e3 * sk["hebelarm"]], r_quelle=sk["quelle"],
             rest_ohne=sk["ohne"], rest_mit=sk["mit"], rest_bester=sk["rest_bester"],
             a_max_sensor=float(np.abs(d["acc_sensor"]).max()), g_rollbedingung=sk["g"])
    if sk["schaetzung"]:
        k["r_schaetz_mm"] = [float(x) for x in 1e3 * sk["schaetzung"]["hebelarm"]]
        k["r_schaetz_fehler_mm"] = [float(x) for x in 1e3 * sk["schaetzung"]["fehler"]]
    if j.sum() > 10:
        k["korr_tan_max"] = float(schwerpunkt_korrektur.effektivwert(sk["tangential"], rate)[j].max())
        k["korr_zen_max"] = float(schwerpunkt_korrektur.effektivwert(sk["zentripetal"], rate)[j].max())
        for name in ("S", "P", "roll"):
            werte = sk["mu"][name][j]
            werte = werte[np.isfinite(werte)]
            if len(werte):
                k[f"mu_{name}_99"] = float(np.percentile(werte, 99))
        werte = sk["mu"]["S"][j]
        werte = werte[np.isfinite(werte)]
        if len(werte):
            k["mu_S_anteil"] = float(np.mean(werte > REIBUNG_ANGENOMMEN))


def zoomfenster(d, sk, dauer=2.0):
    """2 s, in denen die Korrektur im Mittel am größten ist (dort sieht man sie in Bild 9 am besten)."""
    t, rate, j = d["t"], d["rate"], sk["auswahl"]
    if j.sum() < dauer * rate:
        return float(t[0]), float(min(t[-1], t[0] + dauer))
    staerke = np.sum((sk["tangential"] + sk["zentripetal"]) ** 2, axis=1)
    mittel = np.where(j, uniform_filter1d(staerke, int(dauer * rate), mode="nearest"), -1.0)
    halb = int(0.5 * dauer * rate)
    innen = np.flatnonzero(j)[halb:-halb] if j.sum() > 2 * halb + 1 else np.flatnonzero(j)
    mitte = innen[np.argmax(mittel[innen])]
    return float(t[mitte] - 0.5 * dauer), float(t[mitte] + 0.5 * dauer)


def kennzahlen(d, e, E, E_glatt, mu, fit, test, vorh, sim, m, f_theo):
    """Neu in Version 2: alle Zahlen für den Bericht und die Prüfungen in einem dict.
    Fehlt eine Größe (z. B. keine Umkehr), steht dort None."""
    modell, rate, t, meta = d["stein"], d["rate"], d["t"], d["meta"]
    I3 = modell.J[2, 2]
    K_tab = d["K_tabelle"]
    k = defaultdict(lambda: None)

    def aus_kopf(schluessel, sonst=None):
        try:
            return float(meta[schluessel])
        except (KeyError, ValueError):
            return sonst

    hoeher = dataclasses.replace(modell, schwerpunkt=modell.schwerpunkt + np.array([0, 0, 1e-3]))
    k.update(name=d["name"], person=d["person"], stab=d["stab"], datum=meta.get("datum", "")[:16],
             dauer=float(t[-1]), rate=rate, messwerte=int(aus_kopf("messwerte", len(t))),
             verloren=int(aus_kopf("verloren", 0)), luecken=d["luecken"], kal_ruhig=meta.get("kalibrierung_ruhig"),
             einbau_grad=aus_kopf("einbau_korrektur_grad"), akku_v=aus_kopf("akku_v"), hochgehoben=d["hochgehoben_s"],
             mu=REIBUNG_ANGENOMMEN, quelle=modell.quelle, masse_g=modell.masse * 1e3, a_mm=modell.a * 1e3,
             kiel_grad=modell.kielwinkel_grad, I=list(modell.hauptmomente * 1e7), rho_x_mm=modell.rho_x * 1e3,
             rho_y_mm=modell.rho_y * 1e3, E_ms=1e3 * stein.max_schwingungsenergie(modell, REIBUNG_ANGENOMMEN),
             f_kipp_modell=float(f_theo[0]), f_roll_modell=float(f_theo[1]),
             f_roll_pro_mm=100 * (stein.lineare_moden(hoeher)[0][1] / f_theo[1] - 1),
             K_kipp0=float(K_tab[0, 0]), K_roll0=float(K_tab[0, 1]),
             f_kipp=m["kipp"]["f_mess"], f_roll=m["roll"]["f_mess"], art=e["art"])

    # Sensor
    k["w_grenze"] = aus_kopf("bereich_dps", 2000) * np.pi / 180
    k["a_grenze"] = aus_kopf("bereich_g", 16) * stein.G
    k["w_max"], k["a_max"] = float(np.abs(d["w"]).max()), float(np.abs(d["acc"]).max())
    kal = (t >= d["kalibrierung"][0]) & (t <= d["kalibrierung"][1])
    if kal.sum() > 10:
        k["g_kal"] = float(np.linalg.norm(d["acc"][kal], axis=1).mean())
        k["gyro_rausch"] = float(d["w"][kal].std(axis=0).max())
    ende = t >= t[-1] - 0.5
    k["ende_ruhig"] = bool(np.linalg.norm(d["w"][ende], axis=1).max() < 0.05)
    k["kipp_ende"] = float(np.degrees(d["kipp"][ende].mean()))
    k["roll_ende"] = float(np.degrees(d["roll"][ende].mean()))
    if "i0" not in e:
        return k

    # Ereignisse
    i0 = e["i0"]
    k.update(t0=e["t0"], dt0=e.get("dt0"), n_i=e.get("n_i"), dt_r=e.get("umkehrzeit"),
             dt_r_fehler=e.get("umkehrzeit_fehler"), halbwertszeit=e.get("halbwertszeit"))
    if e.get("umkehrungen"):
        u = e["umkehrungen"][0]
        k.update(t_r=u["t_r"], n_nach=u["n_nach"], t_nach_umkehr=float(t[-1] - u["t_r"]))
    if e["art"] in ("Umkehr", "keine Umkehr"):
        k["instabil"] = bool(e["n_i"] * K_tab[0, 0] < 0)
    if vorh:
        k["mode"], k["K_treib0"] = vorh["mode"], float(vorh["K"])
    else:
        k["mode"], k["K_treib0"] = "Kippen", float(K_tab[0, 0])
    if e["art"] == "Anstoß":
        k["n_max_anstoss"] = float(d["spin_glatt"][e["i_max"]])
    k["kipp_max"] = float(np.degrees(np.abs(d["kipp"][i0:]).max()))
    k["roll_max"] = float(np.degrees(np.abs(d["roll"][i0:]).max()))

    # Energie: Bilanz bis zur Umkehr (ohne Umkehr: bis der Spin halbiert ist)
    Eg, E0g = E_glatt["E_ges"], E_glatt["E_0"]
    E_ges0, E_00 = startenergie(d, e, E)
    k["E_t0"], k["E0_t0"] = 1e3 * E_ges0, 1e3 * E_00
    if e["art"] == "Umkehr":
        i_ende = e["umkehrungen"][0]["i_r"]
    elif "halbwertszeit" in e:
        i_ende = i0 + int(e["halbwertszeit"] * rate)
    else:
        i_ende = None
    halbe = int(0.5 * rate)
    if i_ende is not None and i_ende > i0 + halbe:
        k["E_tr"], k["E0_tr"] = 1e3 * float(Eg[i_ende]), 1e3 * float(E0g[i_ende])
        k["verlust_tr"] = float(1 - Eg[i_ende] / E_ges0)
        k["E0_max"] = 1e3 * float(E0g[i0:min(len(t), i_ende + int(0.3 * rate))].max())
    abschnitt = slice(i0 + int(0.3 * rate), i_ende if i_ende is not None else min(len(t), i0 + 5 * int(rate)))
    if abschnitt.stop - abschnitt.start > rate:
        steigung = np.polyfit(t[abschnitt], np.log(np.maximum(Eg[abschnitt], 1e-12)), 1)[0]
        if steigung < 0:
            k["E_halbwert"] = float(np.log(2) / -steigung)
    if e["art"] != "Anstoß" and len(Eg) > i0 + halbe:
        k["E_zunahme"] = float(Eg[i0 + halbe:].max() / Eg[i0:i0 + halbe].max())

    # Eingriff von außen: Ohne äußere Kraft ist |I_3 dn/dt| = |K E_0| höchstens |K|max E.
    # Gemessen wird im Abschnitt, in dem der Stein umkehrt (bzw. der Spin abfällt).
    if e["art"] in ("Umkehr", "keine Umkehr"):
        bis = min(len(t), (i_ende if i_ende is not None else i0 + 3 * int(rate)) + halbe)
        j = slice(i0 + int(0.4 * rate), bis)
        if j.stop - j.start > 10:
            dn = np.gradient(glaetten(d["spin"], rate, 0.1), t)[j]
            verhaeltnis = np.abs(dn) / (np.abs(K_tab).max() * np.maximum(Eg[j], 1e-9) / I3)
            k["eingriff"] = float(verhaeltnis.max())
            k["eingriff_t"] = float(t[j][np.argmax(verhaeltnis)])

    # Rutschen: nötige Reibung, solange sich der Stein nach dem Loslassen bewegt
    bewegt = np.linalg.norm(d["w"][i0:], axis=1) > 0.3
    if bewegt.sum() > 10:
        werte = mu[i0:][bewegt]
        werte = werte[np.isfinite(werte)]
        k["mu_anteil"] = float(np.mean(werte > REIBUNG_ANGENOMMEN))
        k["mu_99"] = float(np.percentile(werte, 99))

    # Wohin die Energie geht: dE/dt = -τ_R |n| - 2 δ E_0 (Reibmoment auf den Spin, Dämpfung der
    # Schwingung), beides kleinste Quadrate über den Abschnitt bis zur Umkehr
    if i_ende is not None and i_ende - (i0 + halbe) > rate:
        j = slice(i0 + halbe, i_ende)
        n_betrag, E0 = np.abs(d["spin_glatt"][j]), E0g[j]
        (tau_R, zwei_delta), *_ = np.linalg.lstsq(-np.column_stack([n_betrag, E0]), np.gradient(Eg, t)[j], rcond=None)
        if tau_R > 0 and zwei_delta > 0:
            ueber_reibung = np.trapezoid(tau_R * n_betrag, t[j])
            ueber_daempfung = np.trapezoid(zwei_delta * E0, t[j])
            k.update(tau_R=1e6 * float(tau_R), delta=0.5 * float(zwei_delta),
                     anteil_reibung=float(ueber_reibung / (ueber_reibung + ueber_daempfung)))
    if e["art"] == "keine Umkehr" and "halbwertszeit" in e:
        j = slice(i0 + int(0.3 * rate), i0 + int(e["halbwertszeit"] * rate))
        if j.stop - j.start > rate:
            steigung = np.polyfit(t[j], d["spin_glatt"][j], 1)[0]
            k["tau_R_abfall"] = float(-np.sign(e["n_i"]) * steigung * I3 * 1e6)

    # Spinmodell, Gl. (41), Vorhersagen, Simulation
    if fit:
        k.update(K_fit=float(fit["K"]), K_fit_fehler=float(fit["fehler"][0]), eps_fit=fit["eps"],
                 eins_minus_p_fit=float(1 - fit["p"]), dt_fit=float(fit["umkehrzeit"]))
        verhaeltnis = fit["K"] / k["K_treib0"]
        k["fit_ok"] = bool(0.05 < verhaeltnis < 2 and k["eins_minus_p_fit"] > 1e-6)
    else:
        k["fit_ok"] = False
    if test:
        k.update(K_41=test["K"], K_41b=test["K_b"])
        if bericht.gueltig(e.get("n_i")):
            k["tau_41"] = float(-np.sign(e["n_i"]) * test["c"] * 1e6)
    if vorh:
        p, n0, K = vorh["p"], vorh["n0"], vorh["K"]
        k.update(dt_46=vorh["umkehrzeit"], eins_minus_p=1 - p, n0=float(n0))
        if 2 * (1 - p) < 1:
            k["dt_46_doppelt"] = float(stein.umkehrzeit_gh(K, n0, 1 - 2 * (1 - p)))
        k["dt_46_halb"] = float(stein.umkehrzeit_gh(K, n0, 1 - 0.5 * (1 - p)))
        k["dt_44A"] = umkehrzeit_gemittelt(d, vorh)
        if k["dt_r"]:
            k["K_eff"] = float(np.log((1 + np.sqrt(p)) ** 2 / (1 - p)) / (abs(n0) * k["dt_r"]))
    amplitude = m.get("amplitude_grad")
    if amplitude:
        k["amp_kipp"], k["amp_roll"] = amplitude["kipp"], amplitude["roll"]
        spalte = 0 if k["mode"] == "Kippen" else 1
        k["amp_treib"] = amplitude["kipp" if spalte == 0 else "roll"]
        k["K_A"] = float(np.interp(k["amp_treib"], AMPLITUDEN_GRAD, K_tab[:, spalte]))
    if sim:
        k.update(dt_sim=sim["umkehrzeit"], eps_sim=sim["eps"], sim_drift=sim["drift"],
                 sim_vergleich_s=sim["vergleich_s"])

    # Wachstum der Schwingung gegen die Erwartung ½ |K| n̄ (n̄ = mittlerer Spin beim Anpassen)
    wachstum = m.get("wachstum")
    if wachstum:
        j = (t >= wachstum["von"]) & (t <= wachstum["bis"])
        n_mittel = float(abs(d["spin_glatt"][j].mean()))
        K0 = abs(K_tab[0, 0 if wachstum["mode"] == "kipp" else 1])
        k.update(gamma=wachstum["gamma"], gamma_mode=wachstum["mode"], gamma_n_mittel=n_mittel,
                 gamma_erw=0.5 * K0 * n_mittel)

    # Weg auf dem Tisch ab dem Loslassen
    pos = d["pos"][i0:]
    k["weg_mm"] = float(np.linalg.norm(np.diff(pos, axis=0), axis=1).sum())
    k["abstand_ende_mm"] = float(np.linalg.norm(pos[-1] - pos[0]))
    k["abstand_max_mm"] = float(np.linalg.norm(pos - pos[0], axis=1).max())
    return k


# Bilder (neu angeordnet in Version 2)

def zeitmarken(ax, e, beschriften=False):
    """Senkrechte Linien bei t0 (Loslassen) und t_r (Umkehr), beschriftet innen am oberen Rand."""
    marken = [(e["t0"], r"$t_0$", ":")] if "t0" in e else []
    marken += [(u["t_r"], r"$t_r$", "--") for u in e.get("umkehrungen", [])]
    for zeit, name, stil in marken:
        ax.axvline(zeit, color=FARBE["grau"], lw=0.8, ls=stil, zorder=1)
        if beschriften:
            ax.text(zeit, 0.98, " " + name, transform=ax.get_xaxis_transform(), va="top", ha="left",
                    color=FARBE["grau"], fontsize=8.5)


def beschriften(ax, buchstabe, titel, griffe=None, namen=None, ncols=4, innen=None):
    """Überschrift des Teilbilds links oben, die Legende direkt darunter, beides über dem Bild,
    so verdeckt die Legende keine Messwerte. Mit innen="best" o. ä. liegt die Legende im Bild."""
    titel = f"({buchstabe})  {titel}"
    if griffe is None:
        griffe, namen = ax.get_legend_handles_labels()
    if griffe and innen is None:
        ax.legend(griffe, namen, loc="lower left", bbox_to_anchor=(0, 1.0), ncols=min(ncols, len(griffe)),
                  title=titel, alignment="left", title_fontproperties={"weight": "bold", "size": 9},
                  borderaxespad=0.2, borderpad=0.1, handlelength=1.6, columnspacing=1.3, handletextpad=0.5)
    else:
        ax.set_title(titel, loc="left", fontweight="bold", fontsize=9)
        if griffe:
            ax.legend(griffe, namen, loc=innen, fontsize=7.5, frameon=True, framealpha=0.85, edgecolor="none")


def duenn(*arrays, hoechstens=20000):
    """Für die Bilder höchstens etwa 20000 Punkte pro Kurve (die PDFs bleiben klein)."""
    schritt = max(1, len(arrays[0]) // hoechstens)
    return [a[::schritt] for a in arrays]


def im_fenster(t, fenster, *arrays):
    """t und die Arrays nur im Zeitfenster, ausgedünnt."""
    j = (t >= fenster[0]) & (t <= fenster[1])
    return duenn(t[j], *[a[j] for a in arrays])


def bild_speichern(ordner, nr, zeichner, d):
    """Zeichnet Bild nr als eigene Datei (PNG und PDF) mit Titel und Angaben zur Messung."""
    name, titel, hoehe = BILDER[nr]
    fig = plt.figure(figsize=(BILDBREITE, hoehe + 0.55), layout="constrained")
    fig.suptitle(f"Bild {nr}: {titel}", x=0.01, ha="left", fontweight="bold")
    fig.supxlabel(d["info"], x=0.01, ha="left", fontsize=7, color=FARBE["grau"], linespacing=1.4)
    zeichner(fig)
    fig.savefig(ordner / f"{name}.png")
    fig.savefig(ordner / f"{name}.pdf")
    plt.close(fig)


def zeichne_rohdaten(fig, d, e):
    a, b = fig.subplots(2, 1, sharex=True)
    t, w, acc = duenn(d["t"], d["w"], d["acc"])
    korrigiert = "acc_sensor" in d   # neu in Version 3: Schwerpunkt-Korrektur an
    if korrigiert:
        _, acc_sensor = duenn(d["t"], d["acc_sensor"])
    for ax in (a, b):
        kalibrierung = ax.axvspan(*d["kalibrierung"], color=FARBE["gitter"], lw=0)
        zeitmarken(ax, e, ax is a)
    # Die Farbe steht in beiden Bildern für dieselbe Achse (Rollen um x, Kippen um y, Spin um z)
    achsen = [(0, FARBE["roll"], "x (lange Achse)"), (1, FARBE["kipp"], "y (Querachse)"),
              (2, FARBE["spin"], "z (Hochachse)")]
    linien = []
    for spalte, farbe, _ in achsen:
        linien += a.plot(t, w[:, spalte], color=farbe, lw=0.7)
        if korrigiert:
            grau, = b.plot(t, acc_sensor[:, spalte], color=FARBE["hell"], lw=0.7, zorder=1)
        b.plot(t, acc[:, spalte], color=farbe, lw=0.7, zorder=2)
    a.set_ylabel(r"$\omega$ / rad s$^{-1}$")
    b.set_ylabel(r"$a$ / m s$^{-2}$")
    b.set_xlabel("$t$ / s   (ganze Messung ab dem Startbefehl)")
    beschriften(a, "a", "Drehraten des Gyroskops, Nullpunkt abgezogen", [kalibrierung] + linien,
                ["Ruhephase (Kalibrierung)"] + [name for *_, name in achsen])
    if korrigiert:
        beschriften(b, "b", "Beschleunigungen im Schwerpunkt (Schwerpunkt-Korrektur an)",
                    [grau], ["am Sensor, wie gemessen"], innen="upper right")
    else:
        beschriften(b, "b", "Beschleunigungen (in Ruhe nur die Schwerkraft, $a_z$ = 9,81 m/s²)")


def zeichne_winkel(fig, d, e, fenster):
    achsen = fig.subplots(4, 1, sharex=True)
    t, kipp, roll, dreh, n, s = im_fenster(d["t"], fenster, d["kipp"], d["roll"], d["dreh"], d["spin"],
                                           d["spin_glatt"])
    for ax in achsen:
        zeitmarken(ax, e, True)
    achsen[0].plot(t, np.degrees(kipp), color=FARBE["kipp"], lw=0.6)
    achsen[0].set_ylabel(r"$\theta_K$ / °")
    beschriften(achsen[0], "a", "Kippen: Schwingung von Spitze zu Spitze (> 0: +x-Spitze oben)")
    achsen[1].plot(t, np.degrees(roll), color=FARBE["roll"], lw=0.6)
    achsen[1].set_ylabel(r"$\theta_R$ / °")
    beschriften(achsen[1], "b", "Rollen: Schwingung von Seite zu Seite (> 0: +y-Seite oben)")
    achsen[2].plot(t, (dreh - dreh[0]) / (2 * np.pi), color=FARBE["spin"])
    achsen[2].set_ylabel(r"$\psi$ / Umdrehungen")
    beschriften(achsen[2], "c", "Drehwinkel um die Senkrechte (steigt bis zur Umkehr, fällt danach)")
    achsen[3].plot(t, n, color=FARBE["spin"], lw=0.5, alpha=0.35, label="gemessen")
    achsen[3].plot(t, s, color=FARBE["spin"], lw=1.6, label=f"über die Schwingungen gemittelt (σ = {z(GLAETTUNG_S)} s)")
    achsen[3].axhline(0, color=FARBE["grau"], lw=0.6)
    achsen[3].set_ylabel("$n$ / rad s$^{-1}$")
    achsen[3].set_xlabel("$t$ / s")
    achsen[3].set_xlim(fenster)
    beschriften(achsen[3], "d", "Spin $n = u \\cdot \\omega$ (> 0: von oben gegen den Uhrzeigersinn)")


def zeichne_umkehr(fig, d, e, fit, sim, k, fenster):
    # Das Balkenbild (c) bekommt eine eigene Teilfigur, sonst rücken seine langen Beschriftungen
    # auch (a) und (b) nach rechts
    oben, unten = fig.subfigures(2, 1, height_ratios=[4.2, 1.8])
    a, b = oben.subplots(2, 1, height_ratios=[3, 1.05], sharex=True)
    c = unten.subplots()
    t, n, s = im_fenster(d["t"], fenster, d["spin"], d["spin_glatt"])
    a.plot(t, n, color=FARBE["spin"], lw=0.5, alpha=0.35, label="gemessen")
    a.plot(t, s, color=FARBE["spin"], lw=1.8, label="gemessen, gemittelt")
    if fit:
        a.plot(fit["t"], fit["modell"], color=FARBE["grau"], ls="--", lw=1.4, label="Spinmodell Gl. (45)")
    if sim:
        a.plot(*duenn(sim["t"], sim["n"]), color=FARBE["text"], lw=0.8, label="Simulation Gl. (8a), ohne Verluste")
    a.axhline(0, color=FARBE["grau"], lw=0.6)
    zeitmarken(a, e, True)
    zeitmarken(b, e)
    if e["art"] == "Umkehr":
        # Pfeil auf der Seite der Nulllinie, wo vor der Umkehr nichts liegt
        hoehe = -0.35 * e["n_i"]
        a.annotate("", xy=(e["umkehrungen"][0]["t_r"], hoehe), xytext=(e["t0"], hoehe),
                   arrowprops={"arrowstyle": "<->", "color": FARBE["text"], "lw": 1})
        a.text(e["t0"] + 0.5 * e["umkehrzeit"], hoehe, rf"$\Delta t_r$ = {z(e['umkehrzeit'])} s",
               ha="center", va="bottom" if e["n_i"] > 0 else "top",
               bbox={"fc": "white", "ec": "none", "alpha": 0.85, "pad": 1})
    a.set_ylabel(r"Spin $n$ / rad s$^{-1}$")
    a.set_xlim(fenster)
    a.tick_params(labelbottom=False)
    beschriften(a, "a", "Spin um die Senkrechte mit Spinmodell und Simulation", ncols=2)
    if fit:
        b.plot(fit["t"], d["spin"][e["fit"][0]:e["fit"][1] + 1] - fit["modell"], color=FARBE["grau"], lw=0.6)
        b.axhline(0, color=FARBE["text"], lw=0.6)
        b.set_ylabel(r"$n - n_\mathrm{Modell}$")
        beschriften(b, "b", "Residuum: Messung minus Spinmodell (rad/s)")
    else:
        b.text(0.5, 0.5, "Spinmodell nicht angepasst (keine Umkehr und kein Anstoß)", ha="center",
               va="center", transform=b.transAxes, color=FARBE["grau"])
        b.set_yticks([])
        beschriften(b, "b", "Residuum")
    b.set_xlabel("$t$ / s")

    # (c) Umkehrzeiten nebeneinander
    art = e["art"]
    zeilen = [("gemessen", k["dt_r"], FARBE["spin"],
               "keine Umkehr gemessen" if art == "keine Umkehr" else "–"),
              ("Spinmodell Gl. (45), angepasst", k["dt_fit"] if art == "Umkehr" and k["fit_ok"] else None,
               FARBE["grau"], "–" if art != "Umkehr" else "Fit unplausibel"),
              ("Simulation Gl. (8a), ohne Verluste", k["dt_sim"], FARBE["text"], "keine Umkehr"),
              ("Gl. (44) mit K(Amplitude), ohne Verluste", k["dt_44A"], "#7d7c78", "keine Umkehr"),
              ("Gl. (46′), kleine Schwingung, ohne Verluste", k["dt_46"], FARBE["hell"], "–")]
    werte = [wert for _, wert, _, _ in zeilen if bericht.gueltig(wert)]
    if art in ("Umkehr", "keine Umkehr") and werte:
        rechts = max(werte) * 1.3
        for i, (_, wert, farbe, sonst) in enumerate(zeilen):
            if bericht.gueltig(wert):
                fehler = k["dt_r_fehler"] if i == 0 else None
                c.barh(i, wert, color=farbe, height=0.62, xerr=fehler, capsize=3, error_kw={"lw": 0.9})
                c.text(wert + (fehler or 0) + 0.01 * rechts, i, f" {z(wert)} s", va="center", fontsize=8)
            else:
                c.text(0.01 * rechts, i, sonst, va="center", fontsize=8, color=FARBE["grau"])
        c.set_yticks(range(len(zeilen)), [name for name, *_ in zeilen], fontsize=8)
        c.invert_yaxis()
        c.set_xlim(0, rechts)
        c.grid(axis="y", visible=False)
        c.set_xlabel(r"$\Delta t_r$ / s")
    else:
        c.axis("off")
        c.text(0.5, 0.5, "Ohne Andrehen gibt es keine Umkehrzeit.", ha="center", va="center",
               transform=c.transAxes, color=FARBE["grau"])
    beschriften(c, "c", "Umkehrzeit: gemessen und vorhergesagt")


def zeichne_spinmodell(fig, d, e, E_glatt, test, fit, k, fenster):
    raster = fig.add_gridspec(2, 2, height_ratios=[1, 1.35])
    a = fig.add_subplot(raster[0, :])
    b = fig.add_subplot(raster[1, 0])
    c = fig.add_subplot(raster[1, 1])
    t, E_ges, E_spin, E_0 = im_fenster(d["t"], fenster, E_glatt["E_ges"], E_glatt["E_spin"], E_glatt["E_0"])
    a.plot(t, E_ges * 1e3, color=FARBE["text"], label=r"gesamt $E$")
    a.plot(t, E_spin * 1e3, color=FARBE["spin"], label=r"Spin $\frac{1}{2} I_3 n^2$")
    a.plot(t, E_0 * 1e3, color=FARBE["grau"], ls="--", label=r"Schwingung $E_0$")
    zeitmarken(a, e, True)
    a.set_xlim(fenster)
    a.set_ylabel("$E$ / mJ")
    a.set_xlabel("$t$ / s")
    beschriften(a, "a", "Energien, über die Schwingungen gemittelt (Gl. 43)")

    if test:
        punkte = b.scatter(test["x"][::20] * 1e3, test["y"][::20] * 1e3, c=test["t"][::20], s=7, lw=0,
                           cmap=LinearSegmentedColormap.from_list("spin", ["#c6eedf", FARBE["spin"], "#0b4a33"]))
        fig.colorbar(punkte, ax=b, label="$t$ / s", shrink=0.9, aspect=30, pad=0.01)
        x = np.linspace(0, test["x"].max() * 1e3, 50)
        b.plot(x, test["K"] * x, color=FARBE["grau"], ls="--", label=f"durch 0: K = {z(test['K'], '+.3f')}")
        b.plot(x, test["K_b"] * x + test["c"] * 1e3, color=FARBE["grau"], ls="-.", lw=0.9,
               label=f"mit Achsenabschnitt: K = {z(test['K_b'], '+.3f')}")
        for K, name, stil in ((k["K_kipp0"], "Kippen", ":"), (k["K_roll0"], "Rollen", (0, (1, 3)))):
            b.plot(x, K * x, color=FARBE["text"], ls=stil, lw=0.9, label=f"Modell {name}: {z(K, '+.3f')}")
        b.axhline(0, color=FARBE["grau"], lw=0.5)
        b.set_xlabel(r"Schwingungsenergie $E_0$ / mJ")
        b.set_ylabel(r"$I_3\,\mathrm{d}n/\mathrm{d}t$ / mN m")
        beschriften(b, "b", "Test von Gl. (41): Drehmoment gegen $E_0$", innen="best")
    else:
        b.axis("off")
        b.text(0.5, 0.5, "Gl. (41) nur bei Umkehr\noder Anstoß auswertbar", ha="center", va="center",
               transform=b.transAxes, color=FARBE["grau"])
        beschriften(b, "b", "Test von Gl. (41)")

    # K hängt von der Amplitude ab (Bewegungsgleichungen, ohne Spin gestartet)
    tabelle = d["K_tabelle"]
    c.plot(AMPLITUDEN_GRAD, tabelle[:, 0], "o-", color=FARBE["kipp"], ms=3.5, label="Modell Kippen")
    c.plot(AMPLITUDEN_GRAD, tabelle[:, 1], "s-", color=FARBE["roll"], ms=3.5, label="Modell Rollen")
    if test and e["art"] == "Umkehr":
        c.axhline(test["K"], color=FARBE["text"], ls=":", lw=1, label="Gl. (41) direkt")
    if fit and k["fit_ok"]:
        c.axhline(fit["K"], color=FARBE["grau"], ls="--", lw=1, label="Fit Gl. (45)")
    if bericht.gueltig(k["K_eff"]):
        c.axhline(np.sign(k["K_treib0"]) * k["K_eff"], color=FARBE["spin"], ls="-.", lw=1.1,
                  label=r"effektiv aus $\Delta t_r$")
    if bericht.gueltig(k["amp_kipp"]):
        c.axvline(k["amp_kipp"], color=FARBE["kipp"], ls="--", lw=0.8, label="gemessene Amplitude")
        c.axvline(k["amp_roll"], color=FARBE["roll"], ls="--", lw=0.8)
    c.axhline(0, color=FARBE["grau"], lw=0.6)
    c.set_xlabel("Amplitude der Schwingung / °")
    c.set_ylabel("$K$")
    beschriften(c, "c", "K abhängig von der Amplitude", ncols=2)


def zeichne_energie(fig, d, e, E, E_glatt, mu, fenster):
    a, b, c = fig.subplots(3, 1, sharex=True)
    modell = d["stein"]
    t, E_ges_roh = im_fenster(d["t"], fenster, E["E_ges"])
    tg, rot, trans, pot, ges = im_fenster(d["t"], fenster, E_glatt["E_rot"], E_glatt["E_trans"], E_glatt["E_pot"],
                                          E_glatt["E_ges"])
    a.plot(t, E_ges_roh * 1e3, color=FARBE["hell"], lw=0.4, label="gesamt, ungemittelt")
    a.plot(tg, ges * 1e3, color=FARBE["text"], label="gesamt")
    a.plot(tg, rot * 1e3, color=FARBE["rot"], label="Drehung")
    a.plot(tg, trans * 1e3, color=FARBE["trans"], label="Schwerpunktbewegung")
    a.plot(tg, pot * 1e3, color=FARBE["pot"], label="Lage")
    a.set_ylabel("$E$ / mJ")
    beschriften(a, "a", "Energieanteile (bei Rollen ohne Gleiten)", ncols=5)

    tg, E0, Ek, Er = im_fenster(d["t"], fenster, E_glatt["E_0"], E_glatt["E_kipp"], E_glatt["E_roll"])
    E_ms = stein.max_schwingungsenergie(modell, REIBUNG_ANGENOMMEN)
    positiv = lambda x: np.where(x > 0, x, np.nan)
    b.semilogy(tg, positiv(E0) * 1e3, color=FARBE["grau"], ls="--", label="Schwingung $E_0$")
    b.semilogy(tg, positiv(Ek) * 1e3, color=FARBE["kipp"], label="Kippen")
    b.semilogy(tg, positiv(Er) * 1e3, color=FARBE["roll"], label="Rollen")
    b.axhline(E_ms * 1e3, color=FARBE["text"], lw=0.9, ls=":",
              label=f"Rutschgrenze Gl. (22), μ = {z(REIBUNG_ANGENOMMEN, '.1f')}")
    oben = max(np.nanmax(E0) if len(E0) else E_ms, E_ms) * 1e3 * 3
    b.set_ylim(oben * 1e-5, oben)
    b.set_ylabel("$E$ / mJ")
    beschriften(b, "b", "Schwingungsenergie (logarithmisch) und Rutschgrenze")

    tm, mu_d, mu_max = im_fenster(d["t"], fenster, mu, maximum_filter1d(mu, int(0.25 * d["rate"])))
    c.plot(tm, mu_d, color=FARBE["hell"], lw=0.5, label="momentan")
    c.plot(tm, mu_max, color=FARBE["text"], lw=1, label="Maximum über 0,25 s")
    c.axhline(REIBUNG_ANGENOMMEN, color=FARBE["pot"], ls="--", lw=0.9, label="Haftreibung angenommen")
    c.set_ylim(0, max(1.6 * REIBUNG_ANGENOMMEN, min(1.0, np.nanpercentile(mu, 99.5) * 1.3)))
    c.set_ylabel(r"$f_t/f_n$")
    c.set_xlabel("$t$ / s")
    c.set_xlim(fenster)
    beschriften(c, "c", "Nötige Reibung: oberhalb der roten Linie müsste der Stein rutschen")
    for ax in (a, b, c):
        zeitmarken(ax, e, True)


def zeichne_moden(fig, d, e, m, fenster):
    a, b, c = fig.subplots(3, 1, sharex=True)
    for ax, name, farbkarte, buchstabe, titel in ((a, "kipp", "Blues", "a", "Kippschwingung"),
                                                   (b, "roll", "Oranges", "b", "Rollschwingung")):
        x = m["eta"][name]
        nper = int(2 * d["rate"])
        if len(x) > nper:
            f, t, P = spectrogram(x - x.mean(), fs=d["rate"], nperseg=nper, noverlap=int(0.9 * nper))
            sichtbar = f <= 2.5 * m["kipp"]["f_theo"]
            leistung = 10 * np.log10(P[sichtbar] + 1e-20)
            ax.pcolormesh(t + d["t"][0], f[sichtbar], leistung, cmap=farbkarte, shading="auto",
                          vmin=np.percentile(leistung, 40), vmax=leistung.max(), rasterized=True)
        ax.axhline(m[name]["f_theo"], color=FARBE["text"], ls="--", lw=0.8)
        gemessen = f"gemessen {z(m[name]['f_mess'])} Hz · " if np.isfinite(m[name]["f_mess"]) else ""
        ax.text(0.005, 0.95, f"{gemessen}Modell {z(m[name]['f_theo'])} Hz (gestrichelt)",
                transform=ax.transAxes, va="top", fontsize=8,
                bbox={"fc": "white", "ec": "none", "alpha": 0.85, "pad": 1})
        ax.set_ylabel("$f$ / Hz")
        ax.grid(False)
        beschriften(ax, buchstabe, f"{titel}: Frequenz über der Zeit (dunkel = stark)")
    t, Ak, Ar = im_fenster(d["t"], fenster, m["kipp"]["huelle"], m["roll"]["huelle"])
    c.semilogy(t, np.degrees(Ak), color=FARBE["kipp"], label="Kippen")
    c.semilogy(t, np.degrees(Ar), color=FARBE["roll"], label="Rollen")
    if "wachstum" in m:
        g = m["wachstum"]
        tt = np.linspace(g["von"], g["bis"], 50)
        c.semilogy(tt, np.degrees(g["A0"] * np.exp(g["gamma"] * (tt - e["t0"]))), color=FARBE["text"], ls="--",
                   label=rf"$A_0 e^{{\gamma t}}$, γ = {z(g['gamma'], '+.2f')} s$^{{-1}}$")
    if len(Ak):
        c.set_ylim(bottom=max(1e-3, 1e-3 * np.degrees(max(Ak.max(), Ar.max()))))
    c.set_ylabel("Amplitude / °")
    c.set_xlabel("$t$ / s")
    c.set_xlim(fenster)
    beschriften(c, "c", "Amplituden (Hüllkurven), logarithmisch: eine Gerade heißt exponentielles Wachstum")
    for ax in (a, b, c):
        zeitmarken(ax, e, True)


def zeichne_simulation(fig, d, e, sim):
    raster = fig.add_gridspec(3, 2, height_ratios=[1.3, 1, 1.05])
    a = fig.add_subplot(raster[0, :])
    b = fig.add_subplot(raster[1, :], sharex=a)
    c = fig.add_subplot(raster[2, 0])
    dd = fig.add_subplot(raster[2, 1], sharex=c)
    i0 = e["i0"]
    n_sim = len(sim["t"])
    t = d["t"][i0:i0 + n_sim]
    a.plot(*duenn(t, d["spin"][i0:i0 + n_sim]), color=FARBE["spin"], lw=0.8, label="gemessen")
    a.plot(*duenn(sim["t"], sim["n"]), color=FARBE["text"], lw=0.8, label="Simulation")
    a.axhline(0, color=FARBE["grau"], lw=0.6)
    a.axvspan(t[0], t[0] + sim["vergleich_s"], color=FARBE["gitter"], lw=0, zorder=0,
              label=rf"Vergleich: $\varepsilon_\mathrm{{rms}}$ = {z(sim['eps'], '.3f')} (Gl. 54)")
    a.set_ylabel(r"Spin $n$ / rad s$^{-1}$")
    a.tick_params(labelbottom=False)
    beschriften(a, "a", "Spin ab dem Loslassen: gemessen und simuliert")
    E0_mess = glaetten(stein.energien(d["stein"], d["u"][i0:i0 + n_sim], d["w"][i0:i0 + n_sim])["E_0"], d["rate"])
    b.plot(*duenn(t, E0_mess * 1e3), color=FARBE["grau"], ls="--", label="gemessen")
    b.plot(*duenn(sim["t"], glaetten(sim["E"]["E_0"], d["rate"]) * 1e3), color=FARBE["text"], label="Simulation")
    b.set_ylabel(r"$E_0$ / mJ")
    b.set_xlabel("$t$ / s")
    beschriften(b, "b", f"Schwingungsenergie (Energie der Simulation schwankt nur um {z(sim['drift'], '.0e')})")
    fenster = min(n_sim, int(2.5 * d["rate"]))
    for ax, name, spalte, farbe, buchstabe in ((c, "Kippen", 0, FARBE["kipp"], "c"),
                                                (dd, "Rollen", 1, FARBE["roll"], "d")):
        ax.plot(t[:fenster], np.degrees(np.arcsin(d["u"][i0:i0 + fenster, spalte])), color=farbe, label="gemessen")
        ax.plot(sim["t"][:fenster], np.degrees(np.arcsin(sim["u"][:fenster, spalte])), color=FARBE["text"], lw=0.8,
                label="Simulation")
        ax.set_ylabel(f"{name} / °")
        ax.set_xlabel("$t$ / s")
        beschriften(ax, buchstabe, f"{name}, die ersten 2,5 s", ncols=2)


def zeichne_position(fig, d, e, fenster):
    a, b = fig.subplots(1, 2, width_ratios=[1, 1.2])
    t, pos = duenn(d["t"], d["pos"], hoechstens=6000)
    karte = LinearSegmentedColormap.from_list("zeit", ["#bcd6f5", FARBE["kipp"], "#0d2f5c"])
    punkte = a.scatter(pos[:, 0], pos[:, 1], c=t, cmap=karte, s=3, lw=0)
    fig.colorbar(punkte, ax=a, label="$t$ / s", shrink=0.9, aspect=30, pad=0.01)
    a.plot(0, 0, "o", color=FARBE["text"], ms=5, label="Kalibrierung")
    marken = [(e["i0"], "s", r"$t_0$")] if "i0" in e else []
    marken += [(e["umkehrungen"][0]["i_r"], "D", r"$t_r$")] if e.get("umkehrungen") else []
    for i, form, name in marken:
        a.plot(*d["pos"][i], form, color=FARBE["text"], mfc="white", ms=5, label=name)
    a.set_aspect("equal", adjustable="datalim")
    a.set_xlabel("$x$ / mm")
    a.set_ylabel("$y$ / mm")
    beschriften(a, "a", "Weg von oben", ncols=3)
    t, pos = im_fenster(d["t"], fenster, d["pos"])
    b.plot(t, pos[:, 0], color=FARBE["text"], label="$x$ (lange Achse bei der Kalibrierung)")
    b.plot(t, pos[:, 1], color=FARBE["grau"], ls="--", label="$y$")
    zeitmarken(b, e, True)
    b.set_xlim(fenster)
    b.set_xlabel("$t$ / s")
    b.set_ylabel("Position / mm")
    beschriften(b, "b", "Position über der Zeit", ncols=2)


def zeichne_schwerpunkt(fig, d, e, sk, fenster):
    """Neu in Version 3: was die Schwerpunkt-Korrektur macht und ob sie zur Rollbedingung passt."""
    raster = fig.add_gridspec(5, 1, height_ratios=[1, 1, 1, 1.05, 1.05], hspace=0.08)
    achsen_zoom = [fig.add_subplot(raster[0])]
    achsen_zoom += [fig.add_subplot(raster[i], sharex=achsen_zoom[0]) for i in (1, 2)]
    dd = fig.add_subplot(raster[3])
    ee = fig.add_subplot(raster[4], sharex=dd)
    zoom = zoomfenster(d, sk)
    g_u = sk["g"] * d["u"]   # die Schwerkraft abziehen, dann ist in Ruhe alles null
    tz, f_P, f_S, f_roll = im_fenster(d["t"], zoom, sk["f_P"] - g_u, sk["f_S"] - g_u, sk["f_roll"] - g_u)
    namen = [("a", 0, FARBE["roll"], "$x$, lange Achse"), ("b", 1, FARBE["kipp"], "$y$, Querachse"),
             ("c", 2, FARBE["spin"], "$z$, Hochachse")]
    for ax, (buchstabe, spalte, farbe, titel) in zip(achsen_zoom, namen):
        griffe = ax.plot(tz, f_P[:, spalte], color=FARBE["hell"], lw=1.0, label="am Sensor (gemessen)")
        griffe += ax.plot(tz, f_S[:, spalte], color=farbe, lw=1.1, label="im Schwerpunkt (korrigiert)")
        griffe += ax.plot(tz, f_roll[:, spalte], color=FARBE["text"], lw=0.9, ls="--",
                          label="aus der Rollbedingung")
        ax.set_ylabel(r"$a - g$ / m s$^{-2}$")
        zeitmarken(ax, e)
        if buchstabe == "a":
            beschriften(ax, buchstabe, f"Beschleunigung ohne Schwerkraft, {titel} (2 s, in denen die Korrektur "
                                       "am größten ist)", griffe, [x.get_label() for x in griffe])
        else:
            beschriften(ax, buchstabe, titel, [], [])   # Legende wie in (a)
        if buchstabe != "c":
            ax.tick_params(labelbottom=False)
    achsen_zoom[-1].set_xlim(zoom)
    achsen_zoom[-1].set_xlabel("$t$ / s")

    r = 1e3 * sk["hebelarm"]
    tg, tan, zen = im_fenster(d["t"], fenster, schwerpunkt_korrektur.effektivwert(sk["tangential"], d["rate"]),
                              schwerpunkt_korrektur.effektivwert(sk["zentripetal"], d["rate"]))
    dd.plot(tg, tan, color=FARBE["kipp"], label=r"Tangentialanteil $\alpha \times r$")
    dd.plot(tg, zen, color=FARBE["spin"], label=r"Zentripetalanteil $\omega \times (\omega \times r)$")
    dd.axvspan(*zoom, color=FARBE["gitter"], lw=0, zorder=0, label="Ausschnitt (a) bis (c)")
    dd.set_ylabel("Effektivwert / m s$^{-2}$")
    dd.set_ylim(bottom=0)
    dd.tick_params(labelbottom=False)
    zeitmarken(dd, e, True)
    beschriften(dd, "d", f"Größe der Korrektur, r = ({z(r[0], '.1f')} | {z(r[1], '.1f')} | {z(r[2], '.1f')}) mm",
                ncols=3)

    breite = int(0.25 * d["rate"])
    kurven = []
    for name, farbe, stil, text in (("P", FARBE["hell"], "-", "gemessen am Sensor (ohne Korrektur)"),
                                    ("S", FARBE["text"], "-", "gemessen im Schwerpunkt"),
                                    ("roll", FARBE["text"], ":", "aus der Rollbedingung")):
        werte = np.nan_to_num(sk["mu"][name], nan=0.0)
        tm, spitze = im_fenster(d["t"], fenster, maximum_filter1d(werte, breite))
        kurven.append(spitze)
        ee.plot(tm, spitze, color=farbe, ls=stil, lw=1.0, label=text)
    ee.axhline(REIBUNG_ANGENOMMEN, color=FARBE["pot"], ls="--", lw=0.9, label="Haftreibung angenommen")
    oben = np.nanpercentile(np.concatenate(kurven), 99.5) if len(kurven[0]) else 1.0
    ee.set_ylim(0, max(1.6 * REIBUNG_ANGENOMMEN, min(1.5, 1.2 * oben)))
    ee.set_ylabel(r"$f_t/f_n$")
    ee.set_xlabel("$t$ / s")
    ee.set_xlim(fenster)
    zeitmarken(ee, e, True)
    beschriften(ee, "e", "Haftreibung, die der Stein braucht (Maximum über 0,25 s)", ncols=2)


# Ablauf

def als_zahl(wert):
    if wert is None:
        return None
    wert = float(wert)
    return wert if np.isfinite(wert) else None


def mm_text(r, format=".1f"):
    """Hebelarm in mm als (x | y | z)."""
    return "(" + " | ".join(z(x, format) for x in r) + ") mm"


def korrektur_text(sk, k=None):
    """Eine Zeile zur Schwerpunkt-Korrektur für Fußzeile der Bilder, Terminal und ergebnis.txt."""
    if sk is None:
        return "Schwerpunkt-Korrektur aus: Beschleunigung wie gemessen, am Ort des Sensors"
    text = f"Schwerpunkt-Korrektur an: r = {mm_text(1e3 * sk['hebelarm'])} ({sk['quelle']})"
    if k is None:
        return text
    if k["r_schaetz_mm"]:
        text += f"; aus dieser Messung geschätzt {mm_text(k['r_schaetz_mm'])}"
    if bericht.gueltig(k["rest_ohne"], k["rest_mit"]):
        text += (f"; Abweichung von der Rollbedingung {z(k['rest_ohne'])} -> {z(k['rest_mit'])} m/s²")
    return text


def schwerpunkt_ergebnis(k):
    """Die Zahlen zur Schwerpunkt-Korrektur für ergebnis.json (leer, wenn sie aus ist)."""
    if not k["sk_an"]:
        return {}
    erg = {"hebelarm_quelle": k["r_quelle"], "a_max_sensor_m_s2": als_zahl(k["a_max_sensor"]),
           "rollbedingung_abweichung_ohne_m_s2": als_zahl(k["rest_ohne"]),
           "rollbedingung_abweichung_mit_m_s2": als_zahl(k["rest_mit"]),
           "rollbedingung_abweichung_geschaetzt_m_s2": als_zahl(k["rest_bester"]),
           "korrektur_tangential_max_m_s2": als_zahl(k["korr_tan_max"]),
           "korrektur_zentripetal_max_m_s2": als_zahl(k["korr_zen_max"]),
           "reibung_gemessen_schwerpunkt_max": als_zahl(k["mu_S_99"]),
           "reibung_gemessen_sensor_max": als_zahl(k["mu_P_99"]),
           "reibung_rollbedingung_max": als_zahl(k["mu_roll_99"]),
           "anteil_zeit_rutschen_gemessen": als_zahl(k["mu_S_anteil"])}
    for i, achse in enumerate("xyz"):
        erg[f"hebelarm_{achse}_mm"] = als_zahl(k["r_mm"][i])
        erg[f"hebelarm_geschaetzt_{achse}_mm"] = als_zahl(k["r_schaetz_mm"][i]) if k["r_schaetz_mm"] else None
        erg[f"hebelarm_geschaetzt_{achse}_fehler_mm"] = (als_zahl(k["r_schaetz_fehler_mm"][i])
                                                         if k["r_schaetz_fehler_mm"] else None)
    return erg


def umkehr_text(d, e, fit, test, vorh, sim):
    """Die Zahlen zur Umkehr in kurzen Zeilen (für ergebnis.txt und das Terminal)."""
    zeilen = []
    if e["art"] == "Umkehr":
        u = e["umkehrungen"][0]
        zeilen += [f"Umkehrzeit gemessen:  Δt_r = t_r − t₀ = {z(e['umkehrzeit'])} s ± {z(e['umkehrzeit_fehler'])} s",
                   f"    t₀ = {z(e['t0'])} s (Loslassen, n_i = {z(e['n_i'], '+.2f')} rad/s),  t_r = {z(u['t_r'])} s",
                   f"    nach der Umkehr bis {z(u['n_nach'], '+.2f')} rad/s"]
        if len(e["umkehrungen"]) > 1:
            zeilen.append("    weitere Vorzeichenwechsel bei t = " + ", ".join(z(w["t_r"]) for w in e["umkehrungen"][1:]) + " s")
    elif e["art"] == "keine Umkehr":
        zeilen.append(f"Keine Umkehr: angedreht mit n_i = {z(e['n_i'], '+.2f')} rad/s bei t₀ = {z(e['t0'])} s")
        if "halbwertszeit" in e:
            zeilen.append(f"    Spin nach {z(e['halbwertszeit'], '.1f')} s auf die Hälfte gefallen")
    elif e["art"] == "Anstoß":
        zeilen += [f"Anstoß ohne Spin bei t₀ = {z(e['t0'])} s,",
                   f"    Spin baut sich auf bis {z(d['spin_glatt'][e['i_max']], '+.2f')} rad/s bei t = {z(d['t'][e['i_max']])} s"]
    else:
        zeilen.append("Keine auswertbare Drehung erkannt." if e["art"] == "kein Spin"
                      else "Keine Bewegung in dieser Messung.")
    if fit:
        zeilen += [f"Spinmodell Gl. (45):  K = {z(fit['K'], '+.3f')} ± {z(fit['fehler'][0], '.1g')},"
                   f"  n₀ = {z(fit['n0'], '+.2f')} rad/s (aus der Energie)",
                   f"    1 − p = {z(1 - fit['p'], '.2g')},  ε_rms = {z(fit['eps'], '.3f')} (Gl. 54)"]
    if test:
        zeilen.append(f"Gl. (41) direkt (I₃ dn/dt gegen E₀):  K = {z(test['K'], '+.3f')}")
    if vorh:
        spalte = 0 if vorh["mode"] == "Kippen" else 1
        zeile = f"Modell-K ({vorh['mode']}, aus Gl. 8a):  {z(d['K_tabelle'][0, spalte], '+.3f')} bei kleiner Amplitude"
        if d.get("amplitude"):
            A = d["amplitude"]["kipp" if spalte == 0 else "roll"]
            zeile += f", {z(np.interp(A, AMPLITUDEN_GRAD, d['K_tabelle'][:, spalte]), '+.3f')} bei {z(A, '.1f')}°"
        zeilen += [zeile,
                   f"Vorhersage Gl. (46′):  Δt_r = {z(vorh['umkehrzeit'])} s",
                   f"    (K bei kleiner Amplitude, 1 − p = {z(1 - vorh['p'], '.2g')} aus den Energien bei t₀)"]
    if sim:
        zeilen.append("Simulation Gl. (8a) ab t₀:  "
                      + (f"Δt_r = {z(sim['umkehrzeit'])} s" if sim["umkehrzeit"] is not None else "keine Umkehr")
                      + f",  ε_rms = {z(sim['eps'], '.3f')} (Gl. 54, über {z(sim['vergleich_s'], '.1f')} s)")
    return zeilen


def auswerten(pfad, ziel):
    d = messung_laden(pfad)
    ziel.mkdir(parents=True, exist_ok=True)
    modell, rate = d["stein"], d["rate"]
    d["spin_glatt"] = glaetten(d["spin"], rate)
    E = stein.energien(modell, d["u"], d["w"])
    E_glatt = {name: glaetten(werte, rate) for name, werte in E.items()}
    fenster = int(0.025 * rate) | 1
    w_punkt = savgol_filter(d["w"], fenster, 2, deriv=1, delta=1 / rate, axis=0)
    mu = stein.noetige_reibung(modell, d["u"], d["w"], w_punkt)

    e = ereignisse(d)
    # neu in Version 3: Beschleunigung auf den Schwerpunkt umrechnen (oder, mit False, wie gemessen lassen)
    sk = schwerpunkt_rechnen(d, e) if SCHWERPUNKT_KORREKTUR else None
    d["info"] += "\n" + korrektur_text(sk)
    f_theo, _ = stein.lineare_moden(modell)
    d["K_tabelle"] = theorie_K(modell)
    K_theo = d["K_tabelle"][0]
    fit = spinmodell_anpassen(d, e, E)
    test = drehmoment_test(d, e, E_glatt)
    vorh = vorhersage(d, e, E, K_theo)
    sim = simulation(d, e)
    m = moden(d, e, f_theo)
    d["amplitude"] = m.get("amplitude_grad")
    k = kennzahlen(d, e, E, E_glatt, mu, fit, test, vorh, sim, m, f_theo)
    schwerpunkt_kennzahlen(k, d, sk)
    pruef = bericht_v3.pruefungen(k)
    zeit = zeitfenster(d, e)

    # Jedes Bild einmal als Funktion, die in eine Figure (eigene Datei) oder in eine Seite des
    # Berichts zeichnet. So sehen Bild und Bericht genau gleich aus.
    zeichner = {1: lambda fig: zeichne_rohdaten(fig, d, e),
                2: lambda fig: zeichne_winkel(fig, d, e, zeit),
                3: lambda fig: zeichne_umkehr(fig, d, e, fit, sim, k, zeit),
                4: lambda fig: zeichne_spinmodell(fig, d, e, E_glatt, test, fit, k, zeit),
                5: lambda fig: zeichne_energie(fig, d, e, E, E_glatt, mu, zeit),
                6: lambda fig: zeichne_moden(fig, d, e, m, zeit),
                7: (lambda fig: zeichne_simulation(fig, d, e, sim)) if sim else None,
                8: lambda fig: zeichne_position(fig, d, e, zeit)}
    if sk is not None and sk["auswahl"].any():   # neu in Version 3
        zeichner[9] = lambda fig: zeichne_schwerpunkt(fig, d, e, sk, zeit)
    for nr, funktion in zeichner.items():
        if funktion:
            bild_speichern(ziel, nr, funktion, d)
    bericht_v3.messbericht(ziel / "0_bericht.pdf", k, pruef,
                        [(nr, BILDER[nr][1], funktion, BILDER[nr][2]) for nr, funktion in zeichner.items() if funktion])

    i0 = e.get("i0", 0)
    j = slice(i0, i0 + int(0.5 * rate))
    gh = modell.parameter_gh()
    erste = e["umkehrungen"][0] if e.get("umkehrungen") else {}
    wachstum, amplitude = m.get("wachstum", {}), m.get("amplitude_grad", {})
    rot = [x for x in pruef if x["status"] == "fehler"]
    gelb = [x for x in pruef if x["status"] == "warnung"]
    ergebnis = {
        "datei": pfad.name, "person": d["person"], "eisenstab_mm": d["stab"],
        "datum": d["meta"].get("datum", ""), "rate_hz": rate, "dauer_s": float(d["t"][-1]),
        "hochgehoben_s": als_zahl(d["hochgehoben_s"]),
        "art": e["art"], "t0_s": als_zahl(e.get("t0")), "t0_fehler_s": als_zahl(e.get("dt0")),
        "n_i_rad_s": als_zahl(e.get("n_i")),
        "t_r_s": als_zahl(erste.get("t_r")), "umkehrzeit_s": als_zahl(e.get("umkehrzeit")),
        "umkehrzeit_fehler_s": als_zahl(e.get("umkehrzeit_fehler")),
        "n_nach_umkehr_rad_s": als_zahl(erste.get("n_nach")),
        "anzahl_vorzeichenwechsel": len(e.get("umkehrungen", [])),
        "halbwertszeit_spin_s": als_zahl(e.get("halbwertszeit")),
        "fit_K": als_zahl(fit["K"]) if fit else None,
        "fit_K_fehler": als_zahl(fit["fehler"][0]) if fit else None,
        "fit_n0_rad_s": als_zahl(fit["n0"]) if fit else None,
        "fit_1_minus_p": als_zahl(1 - fit["p"]) if fit else None,
        "fit_umkehrzeit_s": als_zahl(fit["umkehrzeit"]) if fit else None,
        "fit_eps_rms": als_zahl(fit["eps"]) if fit else None,
        "gl41_K": als_zahl(test["K"]) if test else None,
        "modell_K_kipp": als_zahl(K_theo[0]), "modell_K_roll": als_zahl(K_theo[1]),
        "amplitude_kipp_grad": als_zahl(amplitude.get("kipp")),
        "amplitude_roll_grad": als_zahl(amplitude.get("roll")),
        "vorhersage_mode": vorh["mode"] if vorh else None,
        "vorhersage_1_minus_p": als_zahl(1 - vorh["p"]) if vorh else None,
        "vorhersage_umkehrzeit_s": als_zahl(vorh["umkehrzeit"]) if vorh else None,
        "simulation_umkehrzeit_s": als_zahl(sim["umkehrzeit"]) if sim else None,
        "simulation_eps_rms": als_zahl(sim["eps"]) if sim else None,
        "f_kipp_gemessen_hz": als_zahl(m["kipp"]["f_mess"]), "f_kipp_modell_hz": als_zahl(f_theo[0]),
        "f_roll_gemessen_hz": als_zahl(m["roll"]["f_mess"]), "f_roll_modell_hz": als_zahl(f_theo[1]),
        "wachstum_mode": wachstum.get("mode"), "wachstum_gamma_1_s": als_zahl(wachstum.get("gamma")),
        "E_ges_t0_mJ": als_zahl(1e3 * np.mean(E["E_ges"][j])) if "i0" in e else None,
        "E_0_t0_mJ": als_zahl(1e3 * np.mean(E["E_0"][j])) if "i0" in e else None,
        "E_ms_mJ": als_zahl(1e3 * stein.max_schwingungsenergie(modell, REIBUNG_ANGENOMMEN)),
        "reibung_noetig_max": als_zahl(np.nanpercentile(mu[i0:], 99)),
        "masse_g": modell.masse * 1e3, "a_mm": modell.a * 1e3, "kielwinkel_grad": modell.kielwinkel_grad,
        **{f"gh_{key}": float(v) for key, v in gh.items()}, "modell_quelle": modell.quelle,
        "funkluecken": d["luecken"],
        # neu in Version 2
        "instabile_richtung": k["instabil"],
        "gl44_amplitude_umkehrzeit_s": als_zahl(k["dt_44A"]),
        "K_effektiv": als_zahl(k["K_eff"]), "amplitude_treibend_grad": als_zahl(k["amp_treib"]),
        "modell_K_bei_amplitude": als_zahl(k["K_A"]), "modell_K_treibend": als_zahl(k["K_treib0"]),
        "n0_rad_s": als_zahl(k["n0"]), "eins_minus_p": als_zahl(k["eins_minus_p"]),
        "energieverlust_bis_umkehr": als_zahl(k["verlust_tr"]), "E_t_r_mJ": als_zahl(k["E_tr"]),
        "E_0_max_mJ": als_zahl(k["E0_max"]), "energie_halbwertszeit_s": als_zahl(k["E_halbwert"]),
        "reibmoment_energie_uNm": als_zahl(k["tau_R"]), "daempfung_1_s": als_zahl(k["delta"]),
        "anteil_reibung": als_zahl(k["anteil_reibung"]), "reibmoment_spinabfall_uNm": als_zahl(k["tau_R_abfall"]),
        "gl41_K_mit_achsenabschnitt": als_zahl(k["K_41b"]), "gl41_reibmoment_uNm": als_zahl(k["tau_41"]),
        "eingriff_verhaeltnis": als_zahl(k["eingriff"]), "energie_zunahme": als_zahl(k["E_zunahme"]),
        "anteil_zeit_rutschen": als_zahl(k["mu_anteil"]), "wachstum_erwartet_1_s": als_zahl(k["gamma_erw"]),
        "weg_mm": als_zahl(k["weg_mm"]), "abstand_max_mm": als_zahl(k["abstand_max_mm"]),
        "pruefungen_rot": len(rot), "pruefungen_gelb": len(gelb),
        "pruefungen_rot_text": "; ".join(f"{x['titel']}: {x['text']}" for x in rot),
        "pruefungen_gelb_titel": "; ".join(x["titel"] for x in gelb),
        # neu in Version 3: Schwerpunkt-Korrektur
        "schwerpunkt_korrektur": bool(sk is not None),
        **schwerpunkt_ergebnis(k),
    }
    with open(ziel / "ergebnis.json", "w", encoding="utf-8") as datei:
        json.dump(ergebnis, datei, indent=1, ensure_ascii=False)
    zeilen = umkehr_text(d, e, fit, test, vorh, sim) + [
        f"Moden (Modell / gemessen):  Kippen {z(f_theo[0])} / {z(m['kipp']['f_mess'])} Hz,"
        f"  Rollen {z(f_theo[1])} / {z(m['roll']['f_mess'])} Hz",
        (f"Wachstum der {'Kipp' if wachstum['mode'] == 'kipp' else 'Roll'}schwingung:  "
         f"γ = {z(wachstum['gamma'], '+.3f')} 1/s" if wachstum else "Kein exponentielles Wachstum ausgewertet."),
        f"Modell-K bei kleiner Amplitude:  Kippen {z(K_theo[0], '+.4f')},  Rollen {z(K_theo[1], '+.4f')}",
        f"Rutschgrenze Gl. (22) mit μ = {z(REIBUNG_ANGENOMMEN)}:  E_ms = {z(ergebnis['E_ms_mJ'], '.3f')} mJ,"
        f"  nötige Reibung (99 % der Zeit nach t₀) bis {z(ergebnis['reibung_noetig_max'])}",
    ]
    if bericht.gueltig(k["dt_44A"]):
        zeilen.append(f"Gl. (44) mit K(Amplitude), ohne Verluste:  Δt_r = {z(k['dt_44A'])} s")
    if bericht.gueltig(k["verlust_tr"]):
        zeilen.append(f"Energieverlust bis {'zur Umkehr' if e['art'] == 'Umkehr' else 'zum halben Spin'}:  "
                      f"{z(100 * k['verlust_tr'], '.0f')} %")
    if bericht.gueltig(k["tau_R"]):
        zeilen.append(f"Energiebilanz:  Reibmoment {z(k['tau_R'], '.0f')} µN·m, Dämpfung {z(k['delta'], '.2f')} 1/s")
    zeilen.append(korrektur_text(sk, k))
    zeilen.append(f"Prüfungen:  {len(rot)} rot, {len(gelb)} gelb  (Einzelheiten in 0_bericht.pdf)")
    if e["art"] == "keine Bewegung":   # dann sind Frequenzen und Rutschgrenze nur Rauschen
        groesste = np.linalg.norm(d["w"], axis=1).max()
        zeilen = [f"!! Der Stein bewegt sich in dieser Messung nicht (größte Drehrate {z(groesste)} rad/s).",
                  "   Ausgewertet ist nichts. Lief die Messung, während der Stein gedreht wurde?"]
        if "kalibrierung_von_s" not in d["meta"]:
            zeilen.append("   Die Datei stammt vom alten messen.py, das alles vor der Ruhephase verworfen hat. "
                          "Die Bewegung ist darin nicht enthalten. Bitte messen.command neu starten und neu messen.")
    text = [d["kopf"][0], re.sub(r"[$\\]", "", d["kopf"][1]), re.sub(r"[$\\]", "", d["kopf"][2]).replace("rho", "ρ"),
            ""] + zeilen + ["", "Parameter Gl. (9): " + ", ".join(f"{key} = {z(v, '.4g')}" for key, v in gh.items()),
                            f"Trägheitstensor: {modell.quelle}"]
    (ziel / "ergebnis.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    return ergebnis, zeilen


# Über alle Messungen

def ja(wert):
    """True nur für einen echten Wahrheitswert True (aus JSON/pandas kann auch None oder NaN kommen)."""
    return isinstance(wert, (bool, np.bool_)) and bool(wert)


def gesamt_kennzahlen(tabelle):
    """Die Zahlen für den Gesamtbericht (neu in Version 2)."""
    g = {"anzahl": len(tabelle), "arten": tabelle["art"].value_counts().to_dict()}
    umkehr = tabelle[tabelle["art"] == "Umkehr"]
    ok = umkehr[umkehr["pruefungen_rot"] == 0]
    g["n_umkehr"], g["n_ok"] = len(umkehr), len(ok)
    leer = dict.fromkeys(["C", "C_min", "C_max", "C_streu", "v46_median", "vsim_median", "vsim_min", "vsim_max",
                          "vsim_langsam", "vsim_schnell", "n_grenze", "Keff_median", "KA_verh_median", "tau_E",
                          "E_rest_median", "tauR_median", "tauR_min", "tauR_max", "K41_median", "K41_min", "K41_max",
                          "p_min", "p_max", "T_halb_C", "T_halb_streu", "fsim_langsam", "fsim_schnell",
                          "fmess_langsam", "fmess_schnell"])
    g.update(leer)
    g["K0"] = float(abs(tabelle["modell_K_kipp"].dropna().iloc[0])) if tabelle["modell_K_kipp"].notna().any() else None
    g["C_ausreisser"] = []
    if len(ok):
        n_betrag = ok["n_i_rad_s"].abs()
        C = n_betrag * ok["umkehrzeit_s"]
        g.update(C=float(C.median()), C_min=float(C.min()), C_max=float(C.max()),
                 C_streu=float(C.std() / C.mean()) if len(C) > 1 else 0.0)
        g["C_ausreisser"] = [(name.removesuffix(".csv"), float(c)) for name, c in zip(ok["datei"], C)
                             if abs(c / g["C"] - 1) > 0.25]
        v46 = (ok["umkehrzeit_s"] / ok["vorhersage_umkehrzeit_s"]).dropna()
        vsim = (ok["umkehrzeit_s"] / ok["simulation_umkehrzeit_s"]).dropna()
        if len(v46):
            g["v46_median"] = float(v46.median())
        if len(vsim):
            g.update(vsim_median=float(vsim.median()), vsim_min=float(vsim.min()), vsim_max=float(vsim.max()))
            g["n_grenze"] = float(n_betrag.median())
            langsam = vsim[n_betrag[vsim.index] < g["n_grenze"]]
            schnell = vsim[n_betrag[vsim.index] >= g["n_grenze"]]
            if len(langsam) and len(schnell):
                g.update(vsim_langsam=float(langsam.median()), vsim_schnell=float(schnell.median()))
            # Faktor gegenüber Gl. (46'), für Messung und Simulation, langsame und schnelle Würfe getrennt
            for name, werte in (("fmess", v46), ("fsim", ok["simulation_umkehrzeit_s"] / ok["vorhersage_umkehrzeit_s"])):
                werte = werte.dropna()
                langsam = werte[n_betrag[werte.index] < g["n_grenze"]]
                schnell = werte[n_betrag[werte.index] >= g["n_grenze"]]
                if len(langsam) and len(schnell):
                    g[f"{name}_langsam"], g[f"{name}_schnell"] = float(langsam.median()), float(schnell.median())
        Keff = ok["K_effektiv"].dropna()
        if len(Keff):
            g["Keff_median"] = float(Keff.median())
            verh = (ok["K_effektiv"] / ok["modell_K_bei_amplitude"].abs()).dropna()
            if len(verh):
                g["KA_verh_median"] = float(verh.median())
        rest = (1 - ok["energieverlust_bis_umkehr"]).dropna()
        if len(rest):
            g["E_rest_median"] = float(rest.median())
        # Halbwertszeit der Energie mal Drehrate: konstant, wenn der Verlust pro Umdrehung gleich bleibt
        T = (ok["energie_halbwertszeit_s"] * n_betrag).dropna()
        if len(T):
            g.update(T_halb_C=float(T.median()), T_halb_streu=float(T.std() / T.mean()) if len(T) > 1 else 0.0)
        tauR = ok["reibmoment_energie_uNm"].dropna()
        if len(tauR):
            g.update(tauR_median=float(tauR.median()), tauR_min=float(tauR.min()), tauR_max=float(tauR.max()))
        K41 = ok["gl41_K"].dropna()
        if len(K41):
            g.update(K41_median=float(K41.median()), K41_min=float(K41.min()), K41_max=float(K41.max()))
    angedreht = tabelle[tabelle["art"].isin(["Umkehr", "keine Umkehr"]) & (tabelle["pruefungen_rot"] == 0)]
    if angedreht["eins_minus_p"].notna().any():
        g.update(p_min=float(angedreht["eins_minus_p"].min()), p_max=float(angedreht["eins_minus_p"].max()))
    g["tauR_abfall"] = [float(x) for x in tabelle.loc[tabelle["art"] == "keine Umkehr",
                                                      "reibmoment_spinabfall_uNm"].dropna()]
    g["keine_umkehr_instabil"] = [f"{n.removesuffix('.csv')} ($n_i$ = {bericht.zahl(ni, '+.2f', 'rad/s')})"
                                  for n, ni, inst in zip(tabelle["datei"], tabelle["n_i_rad_s"],
                                                         tabelle["instabile_richtung"])
                                  if ja(inst) and n in set(tabelle.loc[tabelle["art"] == "keine Umkehr", "datei"])]
    gestoert = tabelle[(tabelle["pruefungen_rot"] > 0) & ~tabelle["art"].isin(["keine Bewegung"])]
    g["gestoert"] = [(n.removesuffix(".csv"), text) for n, text in zip(gestoert["datei"], gestoert["pruefungen_rot_text"])]

    # Tabelle für die erste Seite
    kurz = {"Umkehr": "Umkehr", "keine Umkehr": "keine Umkehr", "Anstoß": "Anstoß", "kein Spin": "kein Spin",
            "keine Bewegung": "keine Bewegung"}
    zeilen = []
    for _, r in tabelle.iterrows():
        zahl = bericht.zahl
        verh = r["umkehrzeit_s"] / r["simulation_umkehrzeit_s"] if bericht.gueltig(r["umkehrzeit_s"],
                                                                                   r["simulation_umkehrzeit_s"]) else None
        rot, gelb = int(r["pruefungen_rot"]), int(r["pruefungen_gelb"])
        farbe = bericht.FARBE["fehler"] if rot else bericht.FARBE["warnung"] if gelb else bericht.FARBE["ok"]
        art = kurz.get(r["art"], r["art"])
        if r["art"] == "keine Umkehr" and ja(r["instabile_richtung"]):
            art = "keine Umkehr (instabil)"
        # kurzer Name: probemessung4_janosch_20mm_2 -> probemessung4 (2), Person und Stab in eigener Spalte
        name = re.sub(r"_(kiko|janosch)_\d+(?:\.\d+)?mm", "", r["datei"].removesuffix(".csv"))
        name = re.sub(r"_(\d+)$", r" (\1)", name)
        wer = f"{str(r['person']).capitalize()}, {bericht.zahl(r['eisenstab_mm'], 'g', 'mm')}"
        zeilen.append([(name, bericht.FARBE["hell"] if rot else None), wer, art,
                       zahl(r["n_i_rad_s"], "+.2f"),
                       f"{zahl(r['umkehrzeit_s'], '.2f')} ± {zahl(r['umkehrzeit_fehler_s'], '.2f')}"
                       if bericht.gueltig(r["umkehrzeit_s"]) else "–",
                       zahl(r["vorhersage_umkehrzeit_s"], ".2f"), zahl(r["simulation_umkehrzeit_s"], ".2f"),
                       zahl(verh, ".2f"), bericht.prozent(r["energieverlust_bis_umkehr"]),
                       (f"{rot} rot · {gelb} gelb" if rot or gelb else "alles grün", farbe)])
    g["tabelle"] = zeilen

    # neu in Version 3: Hebelarm über alle Messungen (nur mit Schwerpunkt-Korrektur)
    g["sk_an"] = bool(tabelle.get("schwerpunkt_korrektur", pd.Series([False])).fillna(False).astype(bool).any())
    if g["sk_an"] and "hebelarm_geschaetzt_x_mm" in tabelle:
        gut = tabelle[(tabelle["pruefungen_rot"] == 0) & tabelle["hebelarm_geschaetzt_x_mm"].notna()]
        g["hebelarm_n"] = len(gut)
        g["hebelarm_benutzt"] = [float(tabelle[f"hebelarm_{a}_mm"].dropna().iloc[0]) for a in "xyz"]
        g["hebelarm_quelle"] = str(tabelle["hebelarm_quelle"].dropna().iloc[0])
        if len(gut):
            g["hebelarm_mittel"] = [float(gut[f"hebelarm_geschaetzt_{a}_mm"].mean()) for a in "xyz"]
            g["hebelarm_streu"] = [float(gut[f"hebelarm_geschaetzt_{a}_mm"].std()) if len(gut) > 1 else None
                                   for a in "xyz"]
            ohne, mit = gut["rollbedingung_abweichung_ohne_m_s2"], gut["rollbedingung_abweichung_mit_m_s2"]
            g["rest_ohne_median"], g["rest_mit_median"] = float(ohne.median()), float(mit.median())
            g["rest_besser"] = int((mit < ohne).sum())
    return g


def zeichne_umkehrzeiten(fig, tabelle, g):
    """Umkehrzeiten aller Messungen: gegen |n_i| und gegen die Vorhersagen."""
    a, b = fig.subplots(1, 2, width_ratios=[1.3, 1])
    umkehr = tabelle[tabelle["art"] == "Umkehr"]
    ok = umkehr[umkehr["pruefungen_rot"] == 0]
    gestoert = umkehr[umkehr["pruefungen_rot"] > 0]
    staebe = sorted(ok["eisenstab_mm"].unique())
    karte = LinearSegmentedColormap.from_list("stab", ["#1baf7a", "#2a78d6", "#0d2f5c"])
    for i, stab in enumerate(staebe):
        farbe = karte(i / max(1, len(staebe) - 1))
        teil = ok[ok["eisenstab_mm"] == stab]
        n = teil["n_i_rad_s"].abs()
        a.errorbar(n, teil["umkehrzeit_s"], yerr=teil["umkehrzeit_fehler_s"], fmt="o", color=farbe, ms=5, capsize=2,
                   label=f"gemessen, {z(stab, 'g')} mm")
        a.plot(n, teil["simulation_umkehrzeit_s"], "s", mfc="none", color=FARBE["text"], ms=5,
               label="Simulation" if i == 0 else None)
        a.plot(n, teil["vorhersage_umkehrzeit_s"], "o", mfc="none", color=FARBE["hell"], ms=6,
               label="Gl. (46′)" if i == 0 else None)
        b.plot(teil["vorhersage_umkehrzeit_s"], teil["umkehrzeit_s"], "o", mfc="none", color=farbe, ms=6,
               label="gegen Gl. (46′)" if i == 0 else None)
        b.plot(teil["simulation_umkehrzeit_s"], teil["umkehrzeit_s"], "s", color=farbe, ms=5,
               label="gegen Simulation" if i == 0 else None)
    if len(gestoert):
        a.plot(gestoert["n_i_rad_s"].abs(), gestoert["umkehrzeit_s"], "x", color=FARBE["hell"], ms=6, label="gestört")
    if bericht.gueltig(g["C"]):
        n = np.linspace(0.8 * umkehr["n_i_rad_s"].abs().min(), 1.1 * umkehr["n_i_rad_s"].abs().max(), 100)
        a.plot(n, g["C"] / n, color=FARBE["grau"], ls="--", lw=0.9, label=f"C/|n_i|, C = {z(g['C'], '.1f')} rad")
    a.set_xlabel(r"$|n_i|$ / rad s$^{-1}$")
    a.set_ylabel(r"$\Delta t_r$ / s")
    a.set_ylim(bottom=0)
    beschriften(a, "a", "Umkehrzeit gegen Drehrate beim Loslassen", ncols=2)
    werte = pd.concat([umkehr["umkehrzeit_s"], umkehr["vorhersage_umkehrzeit_s"],
                       umkehr["simulation_umkehrzeit_s"]]).dropna()
    grenze = 1.1 * werte.max() if len(werte) else 1
    b.plot([0, grenze], [0, grenze], color=FARBE["grau"], ls="--", lw=0.8, label="gleich")
    b.set_xlim(0, grenze)
    b.set_ylim(0, grenze)
    b.set_aspect("equal")
    b.set_xlabel(r"$\Delta t_r$ vorhergesagt / s")
    b.set_ylabel(r"$\Delta t_r$ gemessen / s")
    beschriften(b, "b", "Gemessen gegen vorhergesagt", ncols=2)


def zeichne_abweichungen(fig, tabelle, g):
    """Woher die Abweichungen kommen: effektives K, Faktor gegenüber Gl. (46′), Energieverlust gegen den Spin."""
    raster = fig.add_gridspec(2, 2, height_ratios=[1.15, 1])
    a = fig.add_subplot(raster[0, :])
    b = fig.add_subplot(raster[1, 0])
    c = fig.add_subplot(raster[1, 1])
    umkehr = tabelle[tabelle["art"] == "Umkehr"]
    ok = umkehr[umkehr["pruefungen_rot"] == 0]
    for stab in sorted(ok["eisenstab_mm"].unique()):
        K_tab = theorie_K(stein.stein_fuer(stab))
        a.plot(AMPLITUDEN_GRAD, np.abs(K_tab[:, 0]), "-", color=FARBE["kipp"], lw=1.2,
               label=f"Modell |K| Kippen, {z(stab, 'g')} mm")
    a.plot(ok["amplitude_treibend_grad"], ok["K_effektiv"], "o", color=FARBE["spin"], ms=5,
           label=r"$|K_\mathrm{eff}|$ aus der gemessenen Umkehrzeit")
    a.plot(ok["amplitude_treibend_grad"], ok["gl41_K"].abs(), "x", color=FARBE["text"], ms=6,
           label="|K| aus Gl. (41) direkt")
    for _, r in ok.iterrows():
        if bericht.gueltig(r["amplitude_treibend_grad"], r["K_effektiv"]):
            a.annotate(re.sub(r"_(kiko|janosch)_\d+mm", "", r["datei"].removesuffix(".csv"))
                       .replace("probemessung", "P").replace("testmessung", "T"),
                       (r["amplitude_treibend_grad"], r["K_effektiv"]), xytext=(3, -9), textcoords="offset points",
                       fontsize=6.5, color=FARBE["grau"])
    a.set_xlabel("größte Amplitude der treibenden Schwingung / °")
    a.set_ylabel("|K|")
    a.set_ylim(bottom=0)
    beschriften(a, "a", "Effektives K gegen Amplitude (P = probemessung, T = testmessung)", ncols=3)

    # (b) Faktor gegenüber Gl. (46'): wächst er mit dem Spin, ist es die Nichtlinearität (große Schwingung),
    # bleibt er gleich, bremsen Verluste, die mit dem Spin mitwachsen
    n = ok["n_i_rad_s"].abs()
    b.plot(n, ok["umkehrzeit_s"] / ok["vorhersage_umkehrzeit_s"], "o", color=FARBE["spin"], ms=5, label="gemessen")
    b.plot(n, ok["simulation_umkehrzeit_s"] / ok["vorhersage_umkehrzeit_s"], "s", mfc="none", color=FARBE["text"], ms=5,
           label="Simulation ohne Verluste")
    b.axhline(1, color=FARBE["grau"], ls="--", lw=0.8)
    b.set_ylim(bottom=0)
    b.set_xlabel(r"$|n_i|$ / rad s$^{-1}$")
    b.set_ylabel(r"$\Delta t_r$ / Gl. (46′)")
    beschriften(b, "b", "Wie viel länger als Gl. (46′)", ncols=1)

    # (c) Halbwertszeit der Energie gegen den Spin: c/|n| heißt gleicher Verlust pro Umdrehung
    T = ok["energie_halbwertszeit_s"]
    c.plot(n, T, "o", color=FARBE["spin"], ms=5, label="gemessen")
    if bericht.gueltig(g["T_halb_C"]):
        nn = np.linspace(0.8 * n.min(), 1.1 * n.max(), 100)
        c.plot(nn, g["T_halb_C"] / nn, color=FARBE["grau"], ls="--", lw=0.9,
               label=f"{z(g['T_halb_C'], '.1f')} rad / |n_i|")
    c.set_ylim(bottom=0)
    c.set_xlabel(r"$|n_i|$ / rad s$^{-1}$")
    c.set_ylabel("Halbwertszeit der Energie / s")
    beschriften(c, "c", "Energieverlust wächst mit dem Spin", ncols=1)


def kurzname(datei):
    """probemessung4_janosch_20mm_2.csv -> P4 (2), für Achsen mit vielen Messungen."""
    name = re.sub(r"_(kiko|janosch)_\d+(?:\.\d+)?mm", "", datei.removesuffix(".csv"))
    name = re.sub(r"_(\d+)$", r" (\1)", name)
    return (name.replace("messreihe1_messung", "R1-").replace("probemessung", "P")
            .replace("stoss_testmessung", "S").replace("testmessung", "T"))


def zeichne_hebelarm(fig, tabelle, g):
    """Neu in Version 3: geschätzter Hebelarm und Abweichung von der Rollbedingung für alle Messungen."""
    a, b = fig.subplots(2, 1)
    teil = tabelle[tabelle["hebelarm_geschaetzt_x_mm"].notna()].reset_index(drop=True)
    x = np.arange(len(teil))
    gestoert = teil["pruefungen_rot"] > 0
    for i, (achse, farbe) in enumerate((("x", FARBE["roll"]), ("y", FARBE["kipp"]), ("z", FARBE["spin"]))):
        versatz = (i - 1) * 0.18
        werte, fehler = teil[f"hebelarm_geschaetzt_{achse}_mm"], teil[f"hebelarm_geschaetzt_{achse}_fehler_mm"]
        a.errorbar(x[~gestoert] + versatz, werte[~gestoert], yerr=fehler[~gestoert], fmt="o", ms=4, color=farbe,
                   capsize=2, label=f"$r_{achse}$ geschätzt")
        if gestoert.any():
            a.plot(x[gestoert] + versatz, werte[gestoert], "x", color=farbe, ms=5)
        a.axhline(g["hebelarm_benutzt"][i], color=farbe, lw=0.9, ls="--")
    a.plot([], [], color=FARBE["grau"], ls="--", lw=0.9, label="benutzt (HEBELARM_MM)")
    if gestoert.any():
        a.plot([], [], "x", color=FARBE["grau"], label="gestört (rot), zählt nicht")
    a.set_xticks(x, [kurzname(n) for n in teil["datei"]], rotation=60, ha="right", fontsize=7)
    a.set_ylabel("Hebelarm / mm")
    beschriften(a, "a", "Hebelarm aus jeder Messung geschätzt (kleinste Quadrate), Fehlerbalken 1σ", ncols=5)
    b.plot(x, teil["rollbedingung_abweichung_ohne_m_s2"], "o", mfc="none", color=FARBE["grau"], ms=5,
           label="ohne Korrektur (am Sensor)")
    b.plot(x, teil["rollbedingung_abweichung_mit_m_s2"], "o", color=FARBE["text"], ms=4,
           label="mit dem benutzten Hebelarm")
    b.plot(x, teil["rollbedingung_abweichung_geschaetzt_m_s2"], "_", color=FARBE["spin"], ms=10, mew=2,
           label="mit dem eigenen geschätzten Hebelarm")
    b.set_xticks(x, [kurzname(n) for n in teil["datei"]], rotation=60, ha="right", fontsize=7)
    b.set_ylim(bottom=0)
    b.set_ylabel(r"Effektivwert / m s$^{-2}$")
    beschriften(b, "b", "Abweichung der Beschleunigung von der Rollbedingung, solange der Stein frei rollt", ncols=3)


def zusammenfassung():
    """Eine Tabelle, zwei Bilder und der Gesamtbericht über alle ausgewerteten Messungen."""
    ergebnisse = []
    for datei in sorted(AUSWERTORDNER.glob("*/ergebnis.json")):
        with open(datei, encoding="utf-8") as f:
            ergebnisse.append(json.load(f))
    if not ergebnisse:
        return
    tabelle = pd.DataFrame(ergebnisse)
    tabelle.to_csv(AUSWERTORDNER / "zusammenfassung.csv", index=False)
    g = gesamt_kennzahlen(tabelle)
    bilder = []
    if g["n_umkehr"]:
        for name, titel, hoehe, zeichner, texte in (
                ("umkehrzeiten", "Umkehrzeiten aller Messungen", 4.3,
                 lambda fig: zeichne_umkehrzeiten(fig, tabelle, g), bericht.text_gesamt_umkehrzeiten(g)),
                ("abweichungen", "Woher die Abweichungen kommen", 6.2,
                 lambda fig: zeichne_abweichungen(fig, tabelle, g), bericht.text_gesamt_ursachen(g))):
            fig = plt.figure(figsize=(BILDBREITE, hoehe + 0.3), layout="constrained")
            fig.suptitle(titel, x=0.01, ha="left", fontweight="bold")
            zeichner(fig)
            fig.savefig(AUSWERTORDNER / f"{name}.png")
            fig.savefig(AUSWERTORDNER / f"{name}.pdf")
            plt.close(fig)
            bilder.append((titel, zeichner, hoehe, texte))
    if g["sk_an"] and g.get("hebelarm_n"):   # neu in Version 3
        titel, hoehe = "Schwerpunkt-Korrektur: Hebelarm aus allen Messungen", 6.0
        zeichner = lambda fig: zeichne_hebelarm(fig, tabelle, g)
        fig = plt.figure(figsize=(BILDBREITE, hoehe + 0.3), layout="constrained")
        fig.suptitle(titel, x=0.01, ha="left", fontweight="bold")
        zeichner(fig)
        fig.savefig(AUSWERTORDNER / "hebelarm.png")
        fig.savefig(AUSWERTORDNER / "hebelarm.pdf")
        plt.close(fig)
        bilder.append((titel, zeichner, hoehe, bericht_v3.text_gesamt_hebelarm(g)))
    g["kernaussagen"] = bericht.kernaussagen(g)
    g["schluss"] = bericht.schluss_gesamt(g)
    bericht_v3.gesamtbericht(AUSWERTORDNER / "gesamtbericht.pdf", g, bilder)


def main():
    global SCHWERPUNKT_KORREKTUR, AUSWERTORDNER
    argumente = sys.argv[1:]
    alle = "--alle" in argumente
    auswahl = [a for a in argumente if not a.startswith("--")]
    if "--mit" in argumente or "--ohne" in argumente:   # neu in Version 3: Einstellung für einen Lauf überstimmen
        SCHWERPUNKT_KORREKTUR = "--mit" in argumente
    AUSWERTORDNER = ziel_ordner(SCHWERPUNKT_KORREKTUR)
    print("Schwerpunkt-Korrektur " + (f"AN, Hebelarm {HEBELARM_MM if isinstance(HEBELARM_MM, str) else mm_text(HEBELARM_MM)}"
                                      if SCHWERPUNKT_KORREKTUR else "AUS (Beschleunigung wie gemessen)")
          + f", Ergebnisse in {AUSWERTORDNER.relative_to(ORDNER)}/")
    MESSORDNER.mkdir(exist_ok=True)
    AUSWERTORDNER.mkdir(parents=True, exist_ok=True)
    dateien = [p for p in sorted(MESSORDNER.glob("*.csv")) if not p.stem.endswith("_roh")]
    if auswahl:
        dateien = [p for p in dateien if any(p.stem.startswith(a.removesuffix(".csv")) for a in auswahl)]
    elif not alle:   # nur, was neu ist oder sich seit der letzten Auswertung geändert hat
        dateien = [p for p in dateien if not (AUSWERTORDNER / p.stem / "ergebnis.json").exists()
                   or (AUSWERTORDNER / p.stem / "ergebnis.json").stat().st_mtime < p.stat().st_mtime]
    if not dateien:
        print("Keine neuen Messungen in messungen/. (Mit --alle wird alles neu ausgewertet.)")
    for pfad in dateien:
        print(f"\nWerte {pfad.name} aus ...")
        try:
            _, zeilen = auswerten(pfad, AUSWERTORDNER / pfad.stem)
            print("\n".join("  " + zeile for zeile in zeilen))
        except Exception as fehler:
            print(f"  !! Das ging schief: {type(fehler).__name__}: {fehler}")
    try:
        zusammenfassung()
    except Exception as fehler:
        print(f"\n!! Die Übersicht über alle Messungen ging schief: {type(fehler).__name__}: {fehler}")
    print(f"\nFertig. Bilder, Berichte (0_bericht.pdf) und Zahlen liegen in {AUSWERTORDNER.relative_to(ORDNER)}/,"
          " der Gesamtbericht in gesamtbericht.pdf.")
    if "--nicht-oeffnen" not in argumente:   # Ordner gleich im Finder / Explorer zeigen
        ziel = AUSWERTORDNER / dateien[0].stem if len(dateien) == 1 else AUSWERTORDNER
        if sys.platform == "darwin":
            subprocess.run(["open", str(ziel)], check=False)
        elif sys.platform == "win32":
            os.startfile(ziel)


if __name__ == "__main__":
    main()
