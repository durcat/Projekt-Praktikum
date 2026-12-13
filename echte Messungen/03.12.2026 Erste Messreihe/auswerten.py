"""Auswertung der Wackelstein-Messungen.

Start per Doppelklick auf auswerten.command. Ohne Angaben wertet das Programm jede
Messung in messungen/ aus, für die es noch keine aktuelle Auswertung gibt, und
erneuert danach die Übersicht über alle Messungen. Die Ergebnisse landen in auswertung/:

    auswertung/<messung>/1_rohdaten.png ... 8_position.png   (jeweils auch als PDF)
    auswertung/<messung>/ergebnis.txt                         alle Zahlen zum Nachlesen
    auswertung/zusammenfassung.csv                            eine Zeile pro Messung
    auswertung/umkehrzeiten.png                               Umkehrzeiten aller Messungen

Im Terminal geht auch:
    ./auswerten.command messung1      nur Messungen, deren Dateiname so beginnt
    ./auswerten.command --alle        alles neu auswerten

Welcher Stein zu einer Messung gehört, steht im Dateinamen: messung1_kiko_20mm.csv
heißt Eisenstab 20 mm. Masse, Schwerpunkt und Trägheitstensor kommen dann aus stein.py.

Die Physik folgt Garcia & Hubbard (1988), wie in der Ausarbeitung (Einlage 2):
Spin n = u·w, Rollbedingung v = r × w (Gl. 6), Bewegungsgleichungen (Gl. 3, 8a),
Schwingungsenergie E_0 = E - ½ I_3 n² (Gl. 43), Spinmodell (Gl. 44, 45),
Umkehrzeit (Gl. 46'), mittleres Drehmoment = K E_0 (Gl. 41), Rutschgrenze (Gl. 22)
und das Fehlermaß ε_rms (Gl. 54).
"""
import json
import locale
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")   # nur Dateien schreiben, keine Fenster
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.optimize import curve_fit
from scipy.signal import butter, hilbert, savgol_filter, sosfiltfilt, spectrogram, welch

import stein

ORDNER = Path(__file__).resolve().parent
MESSORDNER = ORDNER / "messungen"
AUSWERTORDNER = ORDNER / "auswertung"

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
    "font.size": 10, "axes.titlesize": 10, "axes.labelsize": 10, "legend.fontsize": 10,
    "xtick.labelsize": 10, "ytick.labelsize": 10, "figure.titlesize": 10,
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
    d["kopf"] = [
        f"{d['name']} · {person.capitalize()} · Eisenstab {z(stab, 'g')} mm" + (f" · {datum}" if datum else ""),
        f"$M$ = {z(modell.masse * 1e3, '.1f')} g · $a$ = {z(modell.a * 1e3)} mm · Kielwinkel "
        f"{z(modell.kielwinkel_grad, '+.2f')}° · Messrate {z(rate, '.1f')} Hz",
        f"$I_1/I_2/I_3$ = {z(I1, '.1f')} / {z(I2, '.1f')} / {z(I3, '.1f')} g cm² · "
        rf"$\rho_x$ = {z(modell.rho_x * 1e3, '.0f')} mm · $\rho_y$ = {z(modell.rho_y * 1e3, '.1f')} mm",
    ]
    if hochgehoben:
        d["kopf"].append(f"ausgewertet bis {z(t[-1], '.1f')} s, bei {z(hochgehoben, '.1f')} s wurde der Stein hochgehoben")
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
    "Umkehr" (angedreht, Spin wechselt das Vorzeichen), "keine Umkehr" (in der stabilen
    Richtung angedreht) oder "Anstoß" (ohne Spin angestoßen, der Spin baut sich selbst auf)."""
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
        e.update(art="kein Spin", i0=i_bew, t0=t[i_bew])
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
    nach dem Loslassen bleibt weg, weil die Mittelung dort noch die Hand mitnimmt."""
    if "fit" not in e:
        return None
    i0, i1 = e["fit"]
    i0 += int(2 * GLAETTUNG_S * d["rate"])
    x = E_glatt["E_0"][i0:i1 + 1]
    y = d["stein"].J[2, 2] * np.gradient(d["spin_glatt"], d["t"])[i0:i1 + 1]
    if len(x) < 10 or np.sum(x * x) == 0:
        return None
    return {"K": float(np.sum(x * y) / np.sum(x * x)), "x": x, "y": y, "t": d["t"][i0:i1 + 1]}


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


# Bilder

def figur(d, titel, zeilen, hoehe=1.9, teilen=True, **optionen):
    fig, achsen = plt.subplots(zeilen, 1, figsize=(6.3, 1.4 + hoehe * zeilen), sharex=teilen,
                               squeeze=False, layout="constrained", **optionen)
    fig.suptitle("\n".join([titel] + d["kopf"]))
    return fig, achsen[:, 0]


def zeitmarken(ax, e, beschriften=False):
    """Senkrechte Linien bei t0 (Loslassen) und t_r (Umkehr)."""
    marken = [(e["t0"], r"$t_0$", ":")] if "t0" in e else []
    marken += [(u["t_r"], r"$t_r$", "--") for u in e.get("umkehrungen", [])]
    for zeit, name, stil in marken:
        ax.axvline(zeit, color=FARBE["grau"], lw=0.8, ls=stil)
        if beschriften:
            ax.text(zeit, 1.0, " " + name, transform=ax.get_xaxis_transform(), va="bottom",
                    color=FARBE["grau"])


def duenn(*arrays, hoechstens=20000):
    """Für die Bilder höchstens etwa 20000 Punkte pro Kurve (die PDFs bleiben klein)."""
    schritt = max(1, len(arrays[0]) // hoechstens)
    return [a[::schritt] for a in arrays]


def speichern(fig, ordner, name):
    fig.savefig(ordner / f"{name}.png")
    fig.savefig(ordner / f"{name}.pdf")
    plt.close(fig)


def bild_rohdaten(d, e, ordner):
    fig, (a, b) = figur(d, "Rohdaten: alle 6 Achsen des Sensors (Körpersystem des Steins)", 2, 2.4)
    t, w, acc = duenn(d["t"], d["w"], d["acc"])
    for ax in (a, b):
        kalibrierung = ax.axvspan(*d["kalibrierung"], color=FARBE["gitter"], lw=0)
        zeitmarken(ax, e, ax is a)
    # Die Farbe steht in beiden Bildern für dieselbe Achse (Rollen um x, Kippen um y, Spin um z)
    achsen = [(0, FARBE["roll"], "x (lange Achse)"), (1, FARBE["kipp"], "y (Querachse)"),
              (2, FARBE["spin"], "z (Hochachse)")]
    linien = []
    for spalte, farbe, _ in achsen:
        linien += a.plot(t, w[:, spalte], color=farbe, lw=0.8)
        b.plot(t, acc[:, spalte], color=farbe, lw=0.8)
    a.set_ylabel(r"Drehrate $\omega$ / rad s$^{-1}$")
    b.set_ylabel(r"Beschleunigung $a$ / m s$^{-2}$")
    b.set_xlabel("$t$ / s")
    # eine Legende unter beiden Bildern, so verdeckt sie keine Messwerte
    fig.legend([kalibrierung] + linien, ["Kalibrierung"] + [name for *_, name in achsen],
               loc="outside lower center", ncols=4, handlelength=1.2, columnspacing=1.0)
    speichern(fig, ordner, "1_rohdaten")


def bild_winkel(d, e, ordner):
    fig, achsen = figur(d, "Lage des Steins: Kippen, Rollen, Drehen und Spin", 4, 1.65)
    t, kipp, roll, dreh, n, s = duenn(d["t"], d["kipp"], d["roll"], d["dreh"], d["spin"], d["spin_glatt"])
    for ax in achsen:
        zeitmarken(ax, e, ax is achsen[0])
    achsen[0].plot(t, np.degrees(kipp), color=FARBE["kipp"], lw=0.8)
    achsen[0].set_ylabel("Kippen $\\theta_K$ / °\n(> 0: +x-Spitze oben)")
    achsen[1].plot(t, np.degrees(roll), color=FARBE["roll"], lw=0.8)
    achsen[1].set_ylabel("Rollen $\\theta_R$ / °\n(> 0: +y-Seite oben)")
    achsen[2].plot(t, dreh / (2 * np.pi), color=FARBE["spin"])
    achsen[2].set_ylabel("Drehen $\\psi$ / Umdr.\n(um die Senkrechte)")
    achsen[3].plot(t, n, color=FARBE["spin"], lw=0.6, alpha=0.35, label="gemessen")
    achsen[3].plot(t, s, color=FARBE["spin"], lw=1.6, label=f"gemittelt (Gauß, σ = {z(GLAETTUNG_S)} s)")
    achsen[3].axhline(0, color=FARBE["grau"], lw=0.6)
    achsen[3].set_ylabel("Spin $n$ / rad s$^{-1}$\n(Drehrate um die Senkrechte)")
    achsen[3].set_xlabel("$t$ / s")
    achsen[3].legend(loc="upper right", ncols=2)
    speichern(fig, ordner, "2_winkel")


def umkehr_text(d, e, fit, test, vorh, sim):
    """Die Zahlen zur Umkehr in kurzen Zeilen (für Bild 3, ergebnis.txt und das Terminal)."""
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


def bild_umkehr(d, e, fit, test, vorh, sim, ordner):
    fig = plt.figure(figsize=(6.3, 9.2), layout="constrained")
    fig.suptitle("\n".join(["Umkehrzeit: Spin um die Senkrechte"] + d["kopf"]))
    a, b, c = fig.subplots(3, 1, height_ratios=[3, 1.2, 2.2])
    t, n, s = duenn(d["t"], d["spin"], d["spin_glatt"])
    a.plot(t, n, color=FARBE["spin"], lw=0.6, alpha=0.35, label="gemessen")
    a.plot(t, s, color=FARBE["spin"], lw=1.8, label="gemessen, gemittelt")
    if fit:
        a.plot(fit["t"], fit["modell"], color=FARBE["grau"], ls="--", lw=1.4, label="Spinmodell Gl. (45)")
    if sim:
        a.plot(*duenn(sim["t"], sim["n"]), color=FARBE["text"], lw=0.8, label="Simulation Gl. (8a)")
    a.axhline(0, color=FARBE["grau"], lw=0.6)
    zeitmarken(a, e, True)
    if e["art"] == "Umkehr":
        # Pfeil auf der Seite der Nulllinie, wo vor der Umkehr nichts liegt
        hoehe = -0.35 * e["n_i"]
        a.annotate("", xy=(e["umkehrungen"][0]["t_r"], hoehe), xytext=(e["t0"], hoehe),
                   arrowprops={"arrowstyle": "<->", "color": FARBE["text"], "lw": 1})
        a.text(e["t0"] + 0.5 * e["umkehrzeit"], hoehe, rf"$\Delta t_r$ = {z(e['umkehrzeit'])} s",
               ha="center", va="bottom" if e["n_i"] > 0 else "top")
    a.set_ylabel(r"Spin $n$ / rad s$^{-1}$")
    a.set_xlabel("$t$ / s")
    a.legend(loc="best")
    if fit:
        b.plot(fit["t"], d["spin"][e["fit"][0]:e["fit"][1] + 1] - fit["modell"], color=FARBE["grau"], lw=0.6)
        b.axhline(0, color=FARBE["text"], lw=0.6)
        b.set_xlim(a.get_xlim())
        b.set_ylabel("Residuum\n" + r"$n - n_\mathrm{Modell}$ / rad s$^{-1}$")
        b.set_xlabel("$t$ / s")
    else:
        b.axis("off")
        b.text(0.5, 0.5, "Spinmodell nicht angepasst (keine Umkehr und kein Anstoß)", ha="center",
               va="center", transform=b.transAxes, color=FARBE["grau"])
    c.axis("off")
    zeilen = []   # lange Zeilen umbrechen, sonst schneidet der Bildrand sie ab
    for zeile in umkehr_text(d, e, fit, test, vorh, sim):
        # geschützte Leerzeichen: "Gl. 54" und "K = -0,2" nicht auseinanderreißen
        zeile = zeile.replace("Gl. ", "Gl. ").replace(" = ", " = ")
        einzug = len(zeile) - len(zeile.lstrip()) + 4
        zeilen += textwrap.wrap(zeile, 70, subsequent_indent=" " * einzug)
    c.text(0, 1, "\n".join(zeilen), va="top", linespacing=1.4)
    speichern(fig, ordner, "3_umkehrzeit")


def bild_spinmodell(d, e, E_glatt, test, fit, ordner):
    fig = plt.figure(figsize=(6.3, 9.4), layout="constrained")
    fig.suptitle("\n".join(["Energie zwischen Spin und Schwingung (Gl. 41 und 43)"] + d["kopf"]))
    a, b, c = fig.subplots(3, 1)
    t, E_ges, E_spin, E_0 = duenn(d["t"], E_glatt["E_ges"], E_glatt["E_spin"], E_glatt["E_0"])
    a.plot(t, E_ges * 1e3, color=FARBE["text"], label=r"gesamt $E$")
    a.plot(t, E_spin * 1e3, color=FARBE["spin"], label=r"Spin $\frac{1}{2} I_3 n^2$")
    a.plot(t, E_0 * 1e3, color=FARBE["grau"], ls="--", label=r"Schwingung $E_0$")
    zeitmarken(a, e, True)
    a.set_ylabel("$E$ / mJ")
    a.set_xlabel("$t$ / s   (über die Schwingungen gemittelt)")
    a.legend(loc="upper right")

    if test:
        punkte = b.scatter(test["x"][::20] * 1e3, test["y"][::20] * 1e3, c=test["t"][::20], s=8,
                           cmap=LinearSegmentedColormap.from_list("spin", ["#c6eedf", FARBE["spin"], "#0b4a33"]))
        fig.colorbar(punkte, ax=b, label="$t$ / s")
        x = np.linspace(0, test["x"].max() * 1e3, 50)
        b.plot(x, test["K"] * x, color=FARBE["grau"], ls="--", label=f"Gerade, K = {z(test['K'], '+.3f')}")
        K_theo = d["K_tabelle"][0]
        for K, name, stil in ((K_theo[0], "Kippen", ":"), (K_theo[1], "Rollen", "-.")):
            b.plot(x, K * x, color=FARBE["text"], ls=stil, lw=0.9, label=f"Modell {name}, K = {z(K, '+.3f')}")
        b.set_xlabel(r"Schwingungsenergie $E_0$ / mJ")
        b.set_ylabel(r"$I_3\,\mathrm{d}n/\mathrm{d}t$ / mN m")
        b.legend(loc="best")
    else:
        b.axis("off")
        b.text(0.5, 0.5, "Gl. (41) nur bei Umkehr oder Anstoß auswertbar", ha="center", va="center",
               transform=b.transAxes, color=FARBE["grau"])

    # K hängt von der Amplitude ab (Bewegungsgleichungen, ohne Spin gestartet)
    tabelle = d["K_tabelle"]
    c.plot(AMPLITUDEN_GRAD, tabelle[:, 0], "o-", color=FARBE["kipp"], ms=4, label="Modell, Kippschwingung")
    c.plot(AMPLITUDEN_GRAD, tabelle[:, 1], "s-", color=FARBE["roll"], ms=4, label="Modell, Rollschwingung")
    if fit:
        c.axhline(fit["K"], color=FARBE["grau"], ls="--", lw=1, label=f"Fit Gl. (45): {z(fit['K'], '+.3f')}")
    if test:
        c.axhline(test["K"], color=FARBE["text"], ls=":", lw=1, label=f"Gl. (41) direkt: {z(test['K'], '+.3f')}")
    if d.get("amplitude"):
        for name in ("kipp", "roll"):
            c.axvline(d["amplitude"][name], color=FARBE[name], ls="--", lw=0.8)
        c.text(d["amplitude"]["kipp"], 1.0, " gemessene Amplitude", transform=c.get_xaxis_transform(),
               va="bottom", color=FARBE["grau"])
    c.axhline(0, color=FARBE["grau"], lw=0.6)
    c.set_xlabel("Amplitude der Schwingung / °")
    c.set_ylabel("$K$")
    # Legende unter das Bild, die waagrechten K-Linien laufen über die ganze Breite
    fig.legend(*c.get_legend_handles_labels(), loc="outside lower center", ncols=2)
    speichern(fig, ordner, "4_spinmodell")


def bild_energie(d, e, E, E_glatt, mu, ordner):
    fig, (a, b, c) = figur(d, "Energien und Rollbedingung", 3, 2.2)
    modell = d["stein"]
    t, E_ges_roh = duenn(d["t"], E["E_ges"])
    tg, rot, trans, pot, ges = duenn(d["t"], E_glatt["E_rot"], E_glatt["E_trans"], E_glatt["E_pot"], E_glatt["E_ges"])
    a.plot(t, E_ges_roh * 1e3, color=FARBE["hell"], lw=0.5, label="gesamt, ungemittelt")
    a.plot(tg, ges * 1e3, color=FARBE["text"], label="gesamt")
    a.plot(tg, rot * 1e3, color=FARBE["rot"], label="Drehung")
    a.plot(tg, trans * 1e3, color=FARBE["trans"], label="Schwerpunktbewegung")
    a.plot(tg, pot * 1e3, color=FARBE["pot"], label="Lage")
    a.set_ylabel("$E$ / mJ")
    a.legend(loc="upper right", ncols=2)

    tg, E0, Ek, Er = duenn(d["t"], E_glatt["E_0"], E_glatt["E_kipp"], E_glatt["E_roll"])
    E_ms = stein.max_schwingungsenergie(modell, REIBUNG_ANGENOMMEN)
    positiv = lambda x: np.where(x > 0, x, np.nan)
    b.semilogy(tg, positiv(E0) * 1e3, color=FARBE["grau"], ls="--", label="Schwingung $E_0$")
    b.semilogy(tg, positiv(Ek) * 1e3, color=FARBE["kipp"], label="Kippen")
    b.semilogy(tg, positiv(Er) * 1e3, color=FARBE["roll"], label="Rollen")
    b.axhline(E_ms * 1e3, color=FARBE["text"], lw=0.9, ls=":",
              label=f"Rutschgrenze Gl. (22), μ = {z(REIBUNG_ANGENOMMEN, '.1f')}")
    oben = max(np.nanmax(E0), E_ms) * 1e3 * 3
    b.set_ylim(oben * 1e-5, oben)
    b.set_ylabel("$E$ / mJ")
    b.legend(loc="center right")

    tm, mu_d, mu_max = duenn(d["t"], mu, maximum_filter1d(mu, int(0.25 * d["rate"])))
    c.plot(tm, mu_d, color=FARBE["hell"], lw=0.5, label="nötig, momentan")
    c.plot(tm, mu_max, color=FARBE["text"], lw=1, label="nötig, Maximum über 0,25 s")
    c.axhline(REIBUNG_ANGENOMMEN, color=FARBE["grau"], ls="--", lw=0.8, label="Haftreibung angenommen")
    c.set_ylim(0, max(1.6 * REIBUNG_ANGENOMMEN, min(1.0, np.nanpercentile(mu, 99.5) * 1.3)))
    c.set_ylabel(r"$f_t/f_n$")
    c.set_xlabel("$t$ / s   (oberhalb der gestrichelten Linie müsste der Stein rutschen)")
    c.legend(loc="upper right")
    for ax in (a, b, c):
        zeitmarken(ax, e, ax is a)
    speichern(fig, ordner, "5_energie")


def bild_moden(d, e, m, ordner):
    fig, (a, b, c) = figur(d, "Moden: Kipp- und Rollschwingung (Modalkoordinaten)", 3, 2.2)
    for ax, name, farbkarte, titel in ((a, "kipp", "Blues", "Kippen"), (b, "roll", "Oranges", "Rollen")):
        x = m["eta"][name]
        nper = int(2 * d["rate"])
        if len(x) > nper:
            f, t, P = spectrogram(x - x.mean(), fs=d["rate"], nperseg=nper, noverlap=int(0.9 * nper))
            sichtbar = f <= 2.5 * m["kipp"]["f_theo"]
            leistung = 10 * np.log10(P[sichtbar] + 1e-20)
            ax.pcolormesh(t, f[sichtbar], leistung, cmap=farbkarte, shading="auto",
                          vmin=np.percentile(leistung, 40), vmax=leistung.max(), rasterized=True)
        ax.axhline(m[name]["f_theo"], color=FARBE["text"], ls="--", lw=0.8)
        gemessen = f"gemessen {z(m[name]['f_mess'])} Hz, " if np.isfinite(m[name]["f_mess"]) else ""
        ax.text(0.005, 0.95, f"{titel}: {gemessen}Modell {z(m[name]['f_theo'])} Hz (gestrichelt)",
                transform=ax.transAxes, va="top", bbox={"fc": "white", "ec": "none", "alpha": 0.8, "pad": 1})
        ax.set_ylabel("$f$ / Hz")
        ax.grid(False)
    t, Ak, Ar = duenn(d["t"], m["kipp"]["huelle"], m["roll"]["huelle"])
    c.semilogy(t, np.degrees(Ak), color=FARBE["kipp"], label="Kippen")
    c.semilogy(t, np.degrees(Ar), color=FARBE["roll"], label="Rollen")
    if "wachstum" in m:
        g = m["wachstum"]
        tt = np.linspace(g["von"], g["bis"], 50)
        c.semilogy(tt, np.degrees(g["A0"] * np.exp(g["gamma"] * (tt - e["t0"]))), color=FARBE["text"], ls="--",
                   label=rf"$A_0 e^{{\gamma t}}$, γ = {z(g['gamma'], '+.2f')} s$^{{-1}}$")
    c.set_ylim(bottom=max(1e-3, 1e-3 * np.degrees(max(Ak.max(), Ar.max()))))
    c.set_ylabel("Amplitude / °")
    c.set_xlabel("$t$ / s   (Modell: lineare Schwingung, kleine Winkel, ohne Spin)")
    c.legend(loc="upper right")
    for ax in (a, b, c):
        zeitmarken(ax, e, ax is a)
    speichern(fig, ordner, "6_moden")


def bild_simulation(d, e, sim, ordner):
    fig = plt.figure(figsize=(6.3, 9.0), layout="constrained")
    fig.suptitle("\n".join(["Vergleich mit den Bewegungsgleichungen (Gl. 8a, ohne Verluste)"] + d["kopf"]))
    a, b, c, dd = fig.subplots(4, 1)
    i0 = e["i0"]
    n_sim = len(sim["t"])
    t = d["t"][i0:i0 + n_sim]
    a.plot(*duenn(t, d["spin"][i0:i0 + n_sim]), color=FARBE["spin"], lw=0.8, label="gemessen")
    a.plot(*duenn(sim["t"], sim["n"]), color=FARBE["text"], lw=0.8, label="Simulation")
    a.axhline(0, color=FARBE["grau"], lw=0.6)
    a.axvspan(t[0], t[0] + sim["vergleich_s"], color=FARBE["gitter"], lw=0, zorder=0)
    a.set_ylabel(r"Spin $n$ / rad s$^{-1}$")
    a.legend(loc="best", title=rf"$\varepsilon_\mathrm{{rms}}$ = {z(sim['eps'], '.3f')} (Gl. 54)"
                               "\nim grau hinterlegten Bereich")
    E0_mess = glaetten(stein.energien(d["stein"], d["u"][i0:i0 + n_sim], d["w"][i0:i0 + n_sim])["E_0"], d["rate"])
    b.plot(*duenn(t, E0_mess * 1e3), color=FARBE["grau"], ls="--", label="gemessen")
    b.plot(*duenn(sim["t"], glaetten(sim["E"]["E_0"], d["rate"]) * 1e3), color=FARBE["text"], label="Simulation")
    b.set_ylabel(r"$E_0$ / mJ")
    b.set_xlabel("$t$ / s")
    b.legend(loc="best", title=f"Energie der Simulation\nschwankt um {z(sim['drift'], '.0e')}")
    fenster = min(n_sim, int(2.5 * d["rate"]))
    for ax, name, spalte, farbe in ((c, "Kippen", 0, FARBE["kipp"]), (dd, "Rollen", 1, FARBE["roll"])):
        ax.plot(t[:fenster], np.degrees(np.arcsin(d["u"][i0:i0 + fenster, spalte])), color=farbe)
        ax.plot(sim["t"][:fenster], np.degrees(np.arcsin(sim["u"][:fenster, spalte])), color=FARBE["text"], lw=0.8)
        ax.set_ylabel(f"{name} / °")
    # eine gemeinsame Legende über den beiden Winkelbildern, damit sie keine Schwingung verdeckt
    c.legend([c.lines[0], dd.lines[0], c.lines[1]], ["Kippen gemessen", "Rollen gemessen", "Simulation"],
             loc="lower left", bbox_to_anchor=(0, 1), ncols=3)
    dd.set_xlabel("$t$ / s   (die ersten 2,5 s nach dem Loslassen)")
    speichern(fig, ordner, "7_simulation")


def bild_position(d, e, ordner):
    fig = plt.figure(figsize=(6.3, 8.2), layout="constrained")
    fig.suptitle("\n".join(["Position des Sensors auf dem Boden (aus der Rollbedingung)"] + d["kopf"]))
    a, b = fig.subplots(2, 1, height_ratios=[2.2, 1])
    t, pos = duenn(d["t"], d["pos"], hoechstens=6000)
    karte = LinearSegmentedColormap.from_list("zeit", ["#bcd6f5", FARBE["kipp"], "#0d2f5c"])
    punkte = a.scatter(pos[:, 0], pos[:, 1], c=t, cmap=karte, s=3, lw=0)
    fig.colorbar(punkte, ax=a, label="$t$ / s")
    a.plot(0, 0, "o", color=FARBE["text"], ms=6, label="Start (Kalibrierung)")
    marken = [(e["i0"], "s", r"$t_0$ (Loslassen)")] if "i0" in e else []
    marken += [(e["umkehrungen"][0]["i_r"], "D", r"$t_r$ (Umkehr)")] if e.get("umkehrungen") else []
    for i, form, name in marken:
        a.plot(*d["pos"][i], form, color=FARBE["text"], mfc="white", ms=6, label=name)
    a.set_aspect("equal", adjustable="datalim")
    a.set_xlabel("$x$ / mm  (Richtung der langen Achse bei der Kalibrierung)")
    a.set_ylabel("$y$ / mm")
    a.legend(loc="best")
    t, pos = duenn(d["t"], d["pos"])
    b.plot(t, pos[:, 0], color=FARBE["text"], label="$x$")
    b.plot(t, pos[:, 1], color=FARBE["grau"], ls="--", label="$y$")
    zeitmarken(b, e, True)
    b.set_xlabel("$t$ / s")
    b.set_ylabel("Position / mm")
    b.legend(loc="upper left", ncols=2)
    speichern(fig, ordner, "8_position")


# Ablauf

def als_zahl(wert):
    if wert is None:
        return None
    wert = float(wert)
    return wert if np.isfinite(wert) else None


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
    f_theo, _ = stein.lineare_moden(modell)
    d["K_tabelle"] = theorie_K(modell)
    K_theo = d["K_tabelle"][0]
    fit = spinmodell_anpassen(d, e, E)
    test = drehmoment_test(d, e, E_glatt)
    vorh = vorhersage(d, e, E, K_theo)
    sim = simulation(d, e)
    m = moden(d, e, f_theo)
    d["amplitude"] = m.get("amplitude_grad")

    bild_rohdaten(d, e, ziel)
    bild_winkel(d, e, ziel)
    bild_umkehr(d, e, fit, test, vorh, sim, ziel)
    bild_spinmodell(d, e, E_glatt, test, fit, ziel)
    bild_energie(d, e, E, E_glatt, mu, ziel)
    bild_moden(d, e, m, ziel)
    if sim:
        bild_simulation(d, e, sim, ziel)
    bild_position(d, e, ziel)

    i0 = e.get("i0", 0)
    j = slice(i0, i0 + int(0.5 * rate))
    gh = modell.parameter_gh()
    erste = e["umkehrungen"][0] if e.get("umkehrungen") else {}
    wachstum, amplitude = m.get("wachstum", {}), m.get("amplitude_grad", {})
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
        **{f"gh_{k}": float(v) for k, v in gh.items()}, "modell_quelle": modell.quelle,
        "funkluecken": d["luecken"],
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
    if e["art"] == "keine Bewegung":   # dann sind Frequenzen und Rutschgrenze nur Rauschen
        groesste = np.linalg.norm(d["w"], axis=1).max()
        zeilen = [f"!! Der Stein bewegt sich in dieser Messung nicht (größte Drehrate {z(groesste)} rad/s).",
                  "   Ausgewertet ist nichts. Lief die Messung, während der Stein gedreht wurde?"]
        if "kalibrierung_von_s" not in d["meta"]:
            zeilen.append("   Die Datei stammt vom alten messen.py, das alles vor der Ruhephase verworfen hat. "
                          "Die Bewegung ist darin nicht enthalten. Bitte messen.command neu starten und neu messen.")
    text = [d["kopf"][0], re.sub(r"[$\\]", "", d["kopf"][1]), re.sub(r"[$\\]", "", d["kopf"][2]).replace("rho", "ρ"),
            ""] + zeilen + ["", "Parameter Gl. (9): " + ", ".join(f"{k} = {z(v, '.4g')}" for k, v in gh.items()),
                            f"Trägheitstensor: {modell.quelle}"]
    (ziel / "ergebnis.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    return ergebnis, zeilen


def zusammenfassung():
    """Eine Tabelle und ein Bild über alle ausgewerteten Messungen."""
    ergebnisse = []
    for datei in sorted(AUSWERTORDNER.glob("*/ergebnis.json")):
        with open(datei, encoding="utf-8") as f:
            ergebnisse.append(json.load(f))
    if not ergebnisse:
        return
    tabelle = pd.DataFrame(ergebnisse)
    tabelle.to_csv(AUSWERTORDNER / "zusammenfassung.csv", index=False)
    umkehr = tabelle[tabelle["art"] == "Umkehr"]
    if umkehr.empty:
        return
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.3, 3.6), layout="constrained")
    fig.suptitle("Umkehrzeiten aller Messungen")
    staebe = sorted(umkehr["eisenstab_mm"].unique())
    karte = LinearSegmentedColormap.from_list("stab", ["#9cc3ee", FARBE["kipp"], "#0d2f5c"])
    for i, stab in enumerate(staebe):
        farbe = karte(i / max(1, len(staebe) - 1))
        teil = umkehr[umkehr["eisenstab_mm"] == stab]
        a.errorbar(teil["n_i_rad_s"].abs(), teil["umkehrzeit_s"], yerr=teil["umkehrzeit_fehler_s"], fmt="o",
                   color=farbe, ms=5, capsize=2, label=f"{z(stab, 'g')} mm")
        a.plot(teil["n_i_rad_s"].abs(), teil["vorhersage_umkehrzeit_s"], "o", mfc="none", color=farbe, ms=7)
        b.plot(teil["vorhersage_umkehrzeit_s"], teil["umkehrzeit_s"], "o", color=farbe, ms=5)
    a.set_xlabel(r"$|n_i|$ / rad s$^{-1}$")
    a.set_ylabel(r"$\Delta t_r$ / s")
    a.legend(title="Eisenstab", loc="upper right")
    a.text(0.02, 0.02, "voll: gemessen\noffen: Gl. (46′)", transform=a.transAxes)
    grenze = np.nanmax(np.concatenate([umkehr["umkehrzeit_s"], umkehr["vorhersage_umkehrzeit_s"]])) * 1.1
    b.plot([0, grenze], [0, grenze], color=FARBE["grau"], ls="--", lw=0.8)
    b.set_xlabel(r"$\Delta t_r$ nach Gl. (46′) / s")
    b.set_ylabel(r"$\Delta t_r$ gemessen / s")
    fig.savefig(AUSWERTORDNER / "umkehrzeiten.png")
    fig.savefig(AUSWERTORDNER / "umkehrzeiten.pdf")
    plt.close(fig)


def main():
    argumente = sys.argv[1:]
    alle = "--alle" in argumente
    auswahl = [a for a in argumente if not a.startswith("--")]
    MESSORDNER.mkdir(exist_ok=True)
    AUSWERTORDNER.mkdir(exist_ok=True)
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
    zusammenfassung()
    print(f"\nFertig. Bilder und Zahlen liegen in {AUSWERTORDNER.relative_to(ORDNER)}/")
    if "--nicht-oeffnen" not in argumente:   # Ordner gleich im Finder / Explorer zeigen
        ziel = AUSWERTORDNER / dateien[0].stem if len(dateien) == 1 else AUSWERTORDNER
        if sys.platform == "darwin":
            subprocess.run(["open", str(ziel)], check=False)
        elif sys.platform == "win32":
            os.startfile(ziel)


if __name__ == "__main__":
    main()
