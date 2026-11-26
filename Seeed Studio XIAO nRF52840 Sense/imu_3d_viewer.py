"""Wertet eine IMU-Messung des XIAO nRF52840 Sense aus (CSV von ble_empfang.py),
plottet die Rohdaten und spielt die Bewegung des Boards als 3D-Simulation ab.

    python imu_3d_viewer.py                      # nimmt messungpe_1.csv
    python imu_3d_viewer.py messung2.csv
    python imu_3d_viewer.py messung2.csv --gyro-einheit deg
    python imu_3d_viewer.py --weg roh            # Position ohne Driftkorrektur

CSV-Spalten (Firmware v3, bis 833 Hz):
    t_s         Messzeit in s seit Aufnahmebeginn (aus idx und gemessener Sensorrate)
    idx         Probennummer vom Sensor-FIFO, Lücken = verlorene Proben
    Kommentarzeilen '#': Board-Einstellungen, Gyro-Offset, gemessene Rate (odr_gemessen_hz)
Ältere Formate werden weiter gelesen (v2: n, t_board_ms; v1: t_s = PC-Empfangszeit).
    ax, ay, az  Beschleunigung im Board-Koordinatensystem in m/s^2
                (Ruhe, flach liegend: az ~ +9.81, misst also die Gegenkraft zur Schwerkraft)
    gx, gy, gz  Drehrate um die Board-Achsen in rad/s

Bedienung im 3D-Fenster:
    Leertaste       Play / Pause
    Pfeil links/rechts   einen Messpunkt zurück / vor
    r               rückwärts abspielen
    Pos1 / Ende     an den Anfang / ans Ende springen
    Maus            3D-Ansicht drehen / zoomen
    v               zurück zur Startansicht (Blick wie beim Messstart)

Damit die 3D-Ansicht so aussieht wie in echt:
    1. Einmal mit "python ble_empfang.py --achsentest" prüfen, welche Sensorachse
       zur USB-Buchse zeigt (Board auf die Kante stellen, USB nach oben), und
       unten bei USB_RICHTUNG eintragen.
    2. Messung starten, während das Board ruhig liegt (dabei wird das Gyro
       kalibriert) und du in Richtung der USB-Buchse draufschaust.
    Die Kamera startet dann genau aus dieser Blickrichtung: was im echten Leben
    vorne/links/oben ist, ist es auch auf dem Bildschirm. Die Drehung um die
    Senkrechte (Gieren) ist ohne Magnetometer nur relativ zum Start bekannt.

Verlässlich ist vor allem die Lage (Orientierung). Die Position stammt aus
doppelter Integration der Beschleunigung und ist nur eine grobe Schätzung,
siehe entferne_drift().
"""
import argparse
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.widgets import Button, CheckButtons, Slider
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from scipy.integrate import cumulative_trapezoid
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import butter, sosfiltfilt
from scipy.spatial.transform import Rotation

STANDARD_CSV = Path(__file__).with_name("messungpe_1.csv")

# Abmessungen XIAO nRF52840 Sense in mm (Platine ohne Bauteile)
BOARD_L, BOARD_B, BOARD_H = 21.0, 17.5, 3.5

# Wie der IMU-Chip auf der Platine sitzt, in Sensorkoordinaten:
# Richtung zur USB-Buchse (+x, -x, +y oder -y) und die Normale der Bauteilseite.
# +z = Bauteilseite folgt aus den Messungen (flach liegend az ~ +9.8).
# USB_RICHTUNG ist nicht dokumentiert, per ble_empfang.py --achsentest bestimmt
# (29.10.2026): USB-Buchse nach oben -> "oben zeigt: -x".
USB_RICHTUNG = "-x"
BAUTEILSEITE = "+z"

FARBE_X, FARBE_Y, FARBE_Z = "#d62728", "#2ca02c", "#1f77b4"


# ---------------------------------------------------------------------------
# Auswertung
# ---------------------------------------------------------------------------

def lies_meta(pfad):
    """'# schluessel,wert,...'-Zeilen aus der CSV als dict (Board-Infos, Offset, Rate)."""
    meta = {}
    with open(pfad, encoding="utf-8") as f:
        for zeile in f:
            if zeile.startswith("#"):
                schluessel, _, rest = zeile[1:].strip().partition(",")
                meta[schluessel] = rest
    return meta


def lade_messung(pfad, gyro_einheit="rad"):
    df = pd.read_csv(pfad, comment="#")  # '#'-Zeilen: Statusmeldungen vom Board
    t = df["t_s"].to_numpy(float)
    acc = df[["ax", "ay", "az"]].to_numpy(float)
    gyr = df[["gx", "gy", "gz"]].to_numpy(float)
    if gyro_einheit == "deg":
        gyr = np.radians(gyr)

    if "idx" in df:
        # Firmware v3: Probennummer vom Sensor-FIFO, Rate gegen die Board-Uhr gemessen
        idx = df["idx"].to_numpy()
        meta = lies_meta(pfad)
        verloren = int(idx[-1] - idx[0] + 1 - len(idx))
        if verloren:
            print(f"Hinweis: {verloren} Proben bei der Übertragung verloren (Lücken in idx), "
                  f"Zeitachse stimmt trotzdem.")
        if "odr_gemessen_hz" in meta:
            t = (idx - idx[0]) / float(meta["odr_gemessen_hz"])
        return t, t - t[0], acc, gyr

    if "t_board_ms" in df:
        # Neue Firmware: echte Messzeit vom Board, verlorene Zeilen sieht man am Zähler n
        t_board = df["t_board_ms"].to_numpy(float) / 1000
        verloren = int(df["n"].iloc[-1] - df["n"].iloc[0] + 1 - len(df))
        if verloren:
            print(f"Hinweis: {verloren} Zeile(n) bei der Übertragung verloren (Lücken im Zähler n).")
        return t, t_board - t_board[0], acc, gyr

    # Alte Firmware ohne Board-Zeit: BLE liefert die Zeilen gebündelt
    # (Verbindungsintervall ~30 ms), die Empfangszeiten springen deshalb. Das Board
    # misst aber gleichmäßig, also wird die Zeitachse durch eine Ausgleichsgerade
    # ersetzt. Das stimmt nur, wenn keine Zeile verloren ging.
    i = np.arange(len(t))
    steigung, achse = np.polyfit(i, t, 1)
    t_gleich = achse + steigung * i
    t_gleich -= t_gleich[0]
    return t, t_gleich, acc, gyr


def finde_ruhe(acc, gyr, fs, fenster_s=0.38, a_std_max=0.25, w_max=0.15):
    """Ruhephasen: |a| schwankt kaum und das Board dreht sich (fast) nicht."""
    fenster = max(3, round(fenster_s * fs))
    a_betrag = np.linalg.norm(acc, axis=1)
    mittel = uniform_filter1d(a_betrag, fenster, mode="nearest")
    std = np.sqrt(np.maximum(uniform_filter1d(a_betrag**2, fenster, mode="nearest") - mittel**2, 0))
    w_betrag = maximum_filter1d(np.linalg.norm(gyr, axis=1), fenster, mode="nearest")
    return (std < a_std_max) & (w_betrag < w_max)


def segmente(maske):
    """Liefert (start, ende)-Indexpaare zusammenhängender True-Bereiche."""
    rand = np.diff(np.concatenate([[0], maske.astype(int), [0]]))
    return list(zip(np.flatnonzero(rand == 1), np.flatnonzero(rand == -1) - 1))


class LageFilter:
    """Mahony-Filter: Orientierung (Board -> Welt) aus Gyro, mit der Schwerkraft als Korrektur.

    Das Gyro allein driftet, der Beschleunigungssensor allein ist bei Bewegung
    verfälscht. Der Filter integriert das Gyro und zieht die Lage langsam zur
    gemessenen Schwerkraftrichtung, umso stärker, je näher |a| an g ist. Die
    Drehung um die senkrechte Achse (Gier) ist ohne Magnetometer nicht
    korrigierbar und kann driften.

    Rechnet Probe für Probe mit reinen Python-Floats (bei tausenden Proben pro
    Sekunde viel schneller als scipy-Rotationen pro Schritt) und kann so auch
    live mitlaufen. Quaternion intern als (w, x, y, z).
    """

    def __init__(self, a_start, g_ref=9.81, kp_bewegung=1.0, kp_ruhe=5.0):
        r, _ = Rotation.align_vectors([[0, 0, 1]], [np.asarray(a_start) / np.linalg.norm(a_start)])
        x, y, z, w = r.as_quat()
        self.q = [float(w), float(x), float(y), float(z)]
        self.g_ref, self.kp_bewegung, self.kp_ruhe = g_ref, kp_bewegung, kp_ruhe

    @property
    def quat_xyzw(self):
        w, x, y, z = self.q
        return x, y, z, w

    def schritt(self, a, omega, dt, ruhe=False):
        qw, qx, qy, qz = self.q
        ax, ay, az = a
        wx, wy, wz = omega
        a_betrag = math.sqrt(ax * ax + ay * ay + az * az)
        if a_betrag > 1e-6:
            gewicht = max(0.0, 1.0 - abs(a_betrag - self.g_ref) / (0.3 * self.g_ref))
            kp = self.kp_ruhe if ruhe else self.kp_bewegung * gewicht
            # geschätztes "oben" im Board-System = 3. Zeile der Drehmatrix
            ox, oy, oz = 2 * (qx * qz - qw * qy), 2 * (qy * qz + qw * qx), 1 - 2 * (qx * qx + qy * qy)
            ax, ay, az = ax / a_betrag, ay / a_betrag, az / a_betrag
            wx += kp * (ay * oz - az * oy)
            wy += kp * (az * ox - ax * oz)
            wz += kp * (ax * oy - ay * ox)
        betrag = math.sqrt(wx * wx + wy * wy + wz * wz)
        if betrag > 1e-12:  # q = q * exp(omega dt / 2)
            halb = 0.5 * betrag * dt
            dw, k = math.cos(halb), math.sin(halb) / betrag
            dx, dy, dz = wx * k, wy * k, wz * k
            qw, qx, qy, qz = (qw * dw - qx * dx - qy * dy - qz * dz, qw * dx + qx * dw + qy * dz - qz * dy,
                              qw * dy - qx * dz + qy * dw + qz * dx, qw * dz + qx * dy - qy * dx + qz * dw)
            norm = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
            self.q = [qw / norm, qx / norm, qy / norm, qz / norm]
        return self.q


def mahony_filter(t, acc, gyr, g_ref, ruhe, kp_bewegung=1.0, kp_ruhe=5.0):
    """Ganze Messung durch den LageFilter schicken, liefert scipy-Rotationen."""
    n = len(t)
    fs = (n - 1) / (t[-1] - t[0])
    start = max(5, round(0.25 * fs))  # Startlage aus ~0.25 s Ruhe mitteln
    a0 = acc[ruhe][:start].mean(axis=0) if ruhe[:start].any() else acc[0]
    f = LageFilter(a0, g_ref, kp_bewegung, kp_ruhe)
    t_l, acc_l, gyr_l, ruhe_l = t.tolist(), acc.tolist(), gyr.tolist(), ruhe.tolist()
    quats = [f.quat_xyzw]
    for k in range(1, n):
        g0, g1 = gyr_l[k - 1], gyr_l[k]
        f.schritt(acc_l[k], (0.5 * (g0[0] + g1[0]), 0.5 * (g0[1] + g1[1]), 0.5 * (g0[2] + g1[2])),
                  t_l[k] - t_l[k - 1], ruhe_l[k])
        quats.append(f.quat_xyzw)
    return Rotation.from_quat(quats)


def integriere_weg(t, a_welt, ruhe):
    """Doppelintegration mit Nullgeschwindigkeits-Korrektur (ZUPT).

    In Ruhephasen ist v = 0. Zwischen zwei Ruhephasen wird die Geschwindigkeit
    linear so korrigiert, dass sie am Ende wieder 0 ist. Das entfernt den
    größten Teil der Drift, trotzdem ist der Weg nur eine grobe Schätzung.
    """
    v = np.zeros_like(a_welt)
    for s, e in segmente(~ruhe):
        s0 = max(s - 1, 0)
        v_seg = cumulative_trapezoid(a_welt[s0:e + 2], t[s0:e + 2], axis=0, initial=0)
        if e + 1 < len(t):  # Segment endet in Ruhe -> Drift abziehen
            anteil = (t[s0:e + 2] - t[s0]) / (t[min(e + 1, len(t) - 1)] - t[s0])
            v_seg -= anteil[:, None] * v_seg[-1]
        v[s0:e + 2] = v_seg
    v[ruhe] = 0
    return v, cumulative_trapezoid(v, t, axis=0, initial=0)


def entferne_drift(t, pos, ruhe, grenzfrequenz=0.4):
    """Hochpass auf die Position jedes Bewegungsabschnitts.

    Schon kleine Lagefehler (1° bei 3 g Schütteln = 0.5 m/s^2 Fehlbeschleunigung)
    lassen die Doppelintegration in Sekunden um Meter weglaufen. Übrig bleibt
    nur der schwingende Anteil (oberhalb der Grenzfrequenz), und jeder Abschnitt
    endet wieder am Startpunkt. Annahme: das Board bewegt sich hin und her,
    kommt aber nicht netto woanders an.
    """
    fs = (len(t) - 1) / (t[-1] - t[0])
    sos = butter(2, grenzfrequenz, "highpass", fs=fs, output="sos")
    korrigiert = np.zeros_like(pos)
    for s, e in segmente(~ruhe):
        s0, e1 = max(s - 1, 0), min(e + 2, len(t))
        if e1 - s0 < max(16, 0.8 * fs):  # zu kurz zum Filtern
            continue
        seg = sosfiltfilt(sos, pos[s0:e1], axis=0)
        seg -= np.linspace(seg[0], seg[-1], len(seg))
        korrigiert[s0:e1] = seg
    return korrigiert


def auswerten(pfad, gyro_einheit="rad", weg="hochpass"):
    t_empf, t, acc, gyr = lade_messung(pfad, gyro_einheit)
    fs = (len(t) - 1) / (t[-1] - t[0])
    ruhe = finde_ruhe(acc, gyr, fs)
    if not ruhe.any():
        print("Warnung: keine Ruhephase gefunden, Gyro-Offset und g werden nicht kalibriert.")
        bias, g_ref = np.zeros(3), 9.81
    else:
        bias = gyr[ruhe].mean(axis=0)
        g_ref = np.linalg.norm(acc[ruhe], axis=1).mean()
    gyr_k = gyr - bias

    lagen = mahony_filter(t, acc, gyr_k, g_ref, ruhe)
    a_welt = lagen.apply(acc) - [0, 0, g_ref]
    a_welt[ruhe] = 0
    v, pos = integriere_weg(t, a_welt, ruhe)
    if weg == "hochpass":
        pos = entferne_drift(t, pos, ruhe)

    print(f"{len(t)} Messpunkte, {t[-1]:.2f} s, Abtastrate ~{(len(t) - 1) / t[-1]:.1f} Hz")
    print(f"Gyro-Offset: {np.round(bias, 4)} rad/s,  g gemessen: {g_ref:.3f} m/s^2")
    for s, e in segmente(~ruhe):
        print(f"Bewegung {t[s]:6.2f} s - {t[e]:6.2f} s")
    print(f"Weg-Ausdehnung: {np.ptp(pos, axis=0).round(3)} m (x, y, z)")

    return dict(t=t, t_empf=t_empf, acc=acc, gyr=gyr_k, ruhe=ruhe, lagen=lagen,
                euler=lagen.as_euler("xyz", degrees=True), a_welt=a_welt, v=v, pos=pos,
                g_ref=g_ref, name=Path(pfad).name,
                kopfueber=lies_meta(pfad).get("einbau", "").startswith("kopfueber"))


# ---------------------------------------------------------------------------
# Übersichtsplot
# ---------------------------------------------------------------------------

def schattiere_ruhe(ax, t, ruhe):
    for s, e in segmente(ruhe):
        ax.axvspan(t[s], t[e], color="0.85", lw=0, zorder=0)


def uebersicht(d):
    t = d["t"]
    fig, axs = plt.subplots(5, 1, figsize=(11, 11), sharex=True, constrained_layout=True)
    fig.suptitle(f"{d['name']}  (grau = Ruhephase)")
    zeilen = [
        (d["acc"], "Beschleunigung\n(Board) [m/s²]", ["a_x", "a_y", "a_z"]),
        (d["gyr"], "Drehrate\n(Board) [rad/s]", ["ω_x", "ω_y", "ω_z"]),
        (d["euler"], "Lage [°]", ["Rollen (x)", "Nicken (y)", "Gieren (z)"]),
        (d["a_welt"], "Beschl. ohne g\n(Welt) [m/s²]", ["x", "y", "z"]),
        (d["pos"] * 100, "Position\n(geschätzt) [cm]", ["x", "y", "z"]),
    ]
    for ax, (werte, label, namen) in zip(axs, zeilen):
        schattiere_ruhe(ax, t, d["ruhe"])
        for j, farbe in enumerate([FARBE_X, FARBE_Y, FARBE_Z]):
            ax.plot(t, werte[:, j], color=farbe, lw=1.2, label=namen[j])
        ax.set_ylabel(label)
        ax.grid(alpha=0.3)
        ax.legend(loc="upper right", fontsize=8, ncol=3, frameon=False)
    axs[0].plot(t, np.linalg.norm(d["acc"], axis=1), color="0.3", lw=0.8, ls="--", label="|a|")
    axs[0].legend(loc="upper right", fontsize=8, ncol=4, frameon=False)
    axs[-1].set_xlabel("Zeit [s]")
    return fig


# ---------------------------------------------------------------------------
# 3D-Viewer
# ---------------------------------------------------------------------------

def quader(l, b, h):
    """Ecken und Flächen eines Quaders um den Ursprung."""
    x, y, z = l / 2, b / 2, h / 2
    ecken = np.array([[-x, -y, -z], [x, -y, -z], [x, y, -z], [-x, y, -z],
                      [-x, -y, z], [x, -y, z], [x, y, z], [-x, y, z]])
    flaechen = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [0, 3, 7, 4]]
    return ecken, flaechen


def achse(text):
    """'+x', '-y', ... -> Einheitsvektor in Sensorkoordinaten."""
    return (1 if text[0] == "+" else -1) * np.eye(3)["xyz".index(text[1])]


def montage(kopfueber=False):
    """Drehung vom Platinen-Modell (x = zur USB-Buchse, z = Bauteilseite) in Sensorkoordinaten.

    kopfueber: Daten sind schon um 180° um x gedreht (imu_stream.KOPFUEBER), dann liegt
    die Bauteilseite in diesen Achsen bei -z, die USB-Richtung (x) bleibt gleich."""
    u, z = achse(USB_RICHTUNG), achse(BAUTEILSEITE)
    if kopfueber:
        z = -z
    return Rotation.from_matrix(np.column_stack([u, np.cross(z, u), z]))


class Viewer:
    BILD_MS = 33  # Timer-Intervall

    def __init__(self, d):
        self.d = d
        self.t = d["t"]
        self.n = len(self.t)
        self.k = 0
        self.zeit = 0.0
        self.richtung = 1
        self.laeuft = False
        self.zeige_weg = True
        self.zeige_spur = False
        self.mit_position = True
        self._slider_intern = False

        # Platz für Bewegung: Board-Größe an die Ausdehnung des Wegs anpassen (in cm)
        self.pos = d["pos"] * 100
        ausdehnung = max(np.ptp(self.pos, axis=0).max(), 5.0)
        self.massstab = 0.25 * ausdehnung / BOARD_L
        # Modell im Platinen-System bauen und in Sensorkoordinaten drehen
        ecken, self.flaechen = quader(BOARD_L * self.massstab, BOARD_B * self.massstab,
                                      BOARD_H * self.massstab)
        usb_l = 4 * self.massstab
        usb_ecken, _ = quader(usb_l, 9 * self.massstab, 3 * self.massstab)
        usb_ecken += [BOARD_L * self.massstab / 2 - usb_l / 2 + usb_l * 0.4, 0, BOARD_H * self.massstab]
        m = montage(d["kopfueber"])
        self.ecken, self.usb_ecken = m.apply(ecken), m.apply(usb_ecken)
        self.usb_vektor = achse(USB_RICHTUNG)
        self.pfeil_l = 0.8 * BOARD_L * self.massstab
        # Spitze = USB-Ende des Boards, zeigt wie das Board kippt
        self.spur_ohne_pos = d["lagen"].apply(self.usb_vektor * self.pfeil_l)
        self.spur = self.pos + self.spur_ohne_pos

        self._baue_fenster()
        self._zeichne(0)

    # --- Aufbau -----------------------------------------------------------
    def _baue_fenster(self):
        d = self.d
        self.fig = plt.figure(figsize=(14, 8.5))
        self.fig.canvas.manager.set_window_title(f"IMU 3D – {d['name']}")
        self.ax3 = self.fig.add_axes([0.0, 0.17, 0.6, 0.8], projection="3d")

        self.board = Poly3DCollection([], facecolors="#2e7d32", edgecolors="k", linewidths=0.6, alpha=0.95)
        self.usb = Poly3DCollection([], facecolors="#9e9e9e", edgecolors="k", linewidths=0.5)
        self.ax3.add_collection3d(self.board)
        self.ax3.add_collection3d(self.usb)
        self.pfeile = [self.ax3.plot([], [], [], color=f, lw=2.5)[0] for f in (FARBE_X, FARBE_Y, FARBE_Z)]
        self.weg_linie, = self.ax3.plot([], [], [], color="#ff7f0e", lw=1.8, label="Weg (Mittelpunkt)")
        self.spur_linie, = self.ax3.plot([], [], [], color="#9467bd", lw=1.2, label="Spur der USB-Spitze")
        self.punkt, = self.ax3.plot([], [], [], "o", color="#ff7f0e", ms=4)
        for farbe, a in zip((FARBE_X, FARBE_Y, FARBE_Z), "xyz"):
            usb = f" (USB-Buchse bei {USB_RICHTUNG})" if USB_RICHTUNG[1] == a else ""
            self.ax3.plot([], [], color=farbe, lw=2.5, label=f"Sensor +{a}{usb}")
        self.ax3.legend(loc="upper left", fontsize=8)
        self.ax3.set_xlabel("x [cm]")
        self.ax3.set_ylabel("y [cm]")
        self.ax3.set_zlabel("z [cm] (oben)")
        self._setze_grenzen()
        self._startansicht()
        self.info = self.ax3.text2D(0.98, 0.98, "", transform=self.ax3.transAxes, ha="right", va="top",
                                    family="monospace", fontsize=9)

        # Zeitreihen rechts mit mitlaufendem Cursor
        t = self.t
        reihen = [(d["acc"], "a (Board) [m/s²]"), (d["gyr"], "ω (Board) [rad/s]"), (d["euler"], "Lage [°]"),
                  (self.pos, "Position [cm]")]
        self.cursor = []
        hoehe = 0.18
        for j, (werte, label) in enumerate(reihen):
            ax = self.fig.add_axes([0.66, 0.79 - j * (hoehe + 0.025), 0.32, hoehe])
            schattiere_ruhe(ax, t, d["ruhe"])
            for i, f in enumerate((FARBE_X, FARBE_Y, FARBE_Z)):
                ax.plot(t, werte[:, i], color=f, lw=1)
            ax.set_ylabel(label, fontsize=8)
            ax.tick_params(labelsize=7)
            ax.grid(alpha=0.3)
            ax.set_xlim(t[0], t[-1])
            if j < len(reihen) - 1:
                ax.tick_params(labelbottom=False)
            self.cursor.append(ax.axvline(0, color="k", lw=1))
        ax.set_xlabel("Zeit [s]", fontsize=8)

        # Bedienelemente
        self.slider = Slider(self.fig.add_axes([0.08, 0.1, 0.5, 0.03]), "Zeit [s]", t[0], t[-1], valinit=0)
        self.slider.on_changed(self._slider_bewegt)
        self.tempo = Slider(self.fig.add_axes([0.08, 0.055, 0.2, 0.025]), "Tempo", 0.1, 4.0, valinit=1.0)

        knoepfe = [("|◀", self._an_anfang), ("◀◀", self._rueckwaerts), ("◀|", lambda _: self._schritt(-1)),
                   ("▶ / ❚❚", self._play_pause), ("|▶", lambda _: self._schritt(1)), ("▶▶", self._vorwaerts),
                   ("▶|", self._ans_ende)]
        self.knoepfe = []
        for i, (text, aktion) in enumerate(knoepfe):
            b = Button(self.fig.add_axes([0.08 + i * 0.072, 0.01, 0.065, 0.035]), text)
            b.on_clicked(aktion)
            self.knoepfe.append(b)

        self.optionen = CheckButtons(self.fig.add_axes([0.33, 0.045, 0.27, 0.05]),
                                     ["Weg zeichnen", "Spur der Spitze", "Position verwenden"],
                                     [self.zeige_weg, self.zeige_spur, self.mit_position])
        self.optionen.on_clicked(self._option)
        for label in self.optionen.labels:
            label.set_fontsize(8)

        # Matplotlib belegt Pfeiltasten, r, v und Pos1 schon mit der Toolbar-Navigation
        # (Zoom zurücksetzen usw.), das würde mit der eigenen Steuerung kollidieren.
        for name in ("keymap.home", "keymap.back", "keymap.forward"):
            plt.rcParams[name] = [k for k in plt.rcParams[name] if k not in ("r", "v", "home", "left", "right")]

        self.timer = self.fig.canvas.new_timer(interval=self.BILD_MS)
        self.timer.add_callback(self._tick)
        self.fig.canvas.mpl_connect("key_press_event", self._taste)

        # Blitting: Achsen, Beschriftungen und Zeitreihen werden nur bei Bedarf komplett
        # gezeichnet (Start, Fenstergröße, 3D-Ansicht gedreht) und als Hintergrund
        # gespeichert. Pro Bild kommen nur die beweglichen Teile darüber, das ist um
        # ein Vielfaches schneller als jedes Mal das ganze Fenster neu zu zeichnen.
        regler = [getattr(self.slider, n, None) for n in ("poly", "_handle", "valtext", "vline")]
        self._animiert = [self.board, self.usb, *self.pfeile, self.weg_linie, self.spur_linie, self.punkt,
                          self.info, *self.cursor, *[r for r in regler if r is not None]]
        for a in self._animiert:
            a.set_animated(True)
        self.slider.drawon = False  # sonst zeichnet set_val jedes Mal das ganze Fenster
        self._hintergrund = None
        self.fig.canvas.mpl_connect("draw_event", self._nach_neuzeichnen)

    def _startansicht(self, _=None):
        """Kamera von hinten auf das Board, Blick in Richtung USB-Buchse beim Messstart.

        So sitzt man auch in echt vor dem Board: vorne/links/oben am Bildschirm
        entspricht vorne/links/oben in echt.
        """
        u = self.d["lagen"][0].apply(self.usb_vektor)
        if np.hypot(u[0], u[1]) > 0.3:  # USB zeigt beim Start nicht fast senkrecht
            self.ax3.view_init(elev=30, azim=np.degrees(np.arctan2(u[1], u[0])) + 180)
        self.fig.canvas.draw_idle()

    def _setze_grenzen(self):
        punkte = np.vstack([self.pos, self.spur]) if self.mit_position else self.spur_ohne_pos
        mitte = (punkte.max(axis=0) + punkte.min(axis=0)) / 2
        r = max(np.ptp(punkte, axis=0).max() / 2, BOARD_L * self.massstab) * 1.15
        self.ax3.set_xlim(mitte[0] - r, mitte[0] + r)
        self.ax3.set_ylim(mitte[1] - r, mitte[1] + r)
        self.ax3.set_zlim(mitte[2] - r, mitte[2] + r)
        self.ax3.set_box_aspect((1, 1, 1))

    # --- Zeichnen ---------------------------------------------------------
    def _nach_neuzeichnen(self, _event):
        self._hintergrund = self.fig.canvas.copy_from_bbox(self.fig.bbox)
        self._zeichne_animiert()

    def _zeichne_animiert(self):
        for a in self._animiert:
            if a.get_visible():
                if hasattr(a, "do_3d_projection"):
                    a.do_3d_projection()
                self.fig.draw_artist(a)

    def _blitten(self):
        if self._hintergrund is None:
            self.fig.canvas.draw_idle()
            return
        self.fig.canvas.restore_region(self._hintergrund)
        self._zeichne_animiert()
        self.fig.canvas.blit(self.fig.bbox)

    def _ausgeduennt(self, punkte, k, maximal=3000):
        """Linie bis Probe k, bei hohen Raten nur jeden x-ten Punkt (3D-Zeichnen ist langsam)."""
        schritt = max(1, len(punkte) // maximal)
        return np.vstack([punkte[:k:schritt], punkte[k:k + 1]])

    def _zeichne(self, k):
        self.k = k
        lage = self.d["lagen"][k]
        mitte = self.pos[k] if self.mit_position else np.zeros(3)
        ecken = lage.apply(self.ecken) + mitte
        usb = lage.apply(self.usb_ecken) + mitte
        self.board.set_verts([ecken[f] for f in self.flaechen])
        self.usb.set_verts([usb[f] for f in self.flaechen])
        for pfeil, achse in zip(self.pfeile, np.eye(3)):
            ende = mitte + lage.apply(achse * self.pfeil_l)
            pfeil.set_data_3d(*np.c_[mitte, ende])

        weg = self._ausgeduennt(self.pos, k) if self.mit_position else np.zeros((1, 3))
        self.weg_linie.set_data_3d(*weg.T)
        self.weg_linie.set_visible(self.zeige_weg)
        self.punkt.set_data_3d(*weg[-1:].T)
        self.punkt.set_visible(self.zeige_weg)
        spur = self._ausgeduennt(self.spur if self.mit_position else self.spur_ohne_pos, k)
        self.spur_linie.set_data_3d(*spur.T)
        self.spur_linie.set_visible(self.zeige_spur)

        tk = self.t[k]
        for c in self.cursor:
            c.set_xdata([tk, tk])
        r, p, y = self.d["euler"][k]
        zustand = "Ruhe" if self.d["ruhe"][k] else "Bewegung"
        modus = ("▶" if self.richtung > 0 else "◀") if self.laeuft else "❚❚"
        self.info.set_text(f"{modus}  t = {tk:6.2f} s   [{k + 1}/{self.n}]  {zustand}\n"
                           f"Rollen {r:7.1f}°  Nicken {p:7.1f}°  Gieren {y:7.1f}°\n"
                           f"Pos [cm] {self.pos[k][0]:6.1f} {self.pos[k][1]:6.1f} {self.pos[k][2]:6.1f}")

        self._slider_intern = True
        self.slider.set_val(tk)
        self._slider_intern = False
        self._blitten()

    # --- Steuerung --------------------------------------------------------
    def _gehe_zu_zeit(self, zeit):
        self.zeit = float(np.clip(zeit, self.t[0], self.t[-1]))
        k = int(np.searchsorted(self.t, self.zeit, side="right") - 1)
        self._zeichne(int(np.clip(k, 0, self.n - 1)))

    def _tick(self):
        if not self.laeuft:
            return
        neu = self.zeit + self.richtung * self.tempo.val * self.BILD_MS / 1000
        if neu >= self.t[-1] or neu <= self.t[0]:
            self.laeuft = False
            self.timer.stop()
        self._gehe_zu_zeit(neu)

    def _starte(self, richtung):
        self.richtung = richtung
        if (richtung > 0 and self.k == self.n - 1) or (richtung < 0 and self.k == 0):
            self._gehe_zu_zeit(self.t[0] if richtung > 0 else self.t[-1])
        self.laeuft = True
        self.timer.start()

    def _anhalten(self):
        self.laeuft = False
        self.timer.stop()
        self._zeichne(self.k)

    def _play_pause(self, _=None):
        self._anhalten() if self.laeuft else self._starte(self.richtung)

    def _vorwaerts(self, _=None):
        self._starte(1)

    def _rueckwaerts(self, _=None):
        self._starte(-1)

    def _schritt(self, dk):
        self._anhalten()
        k = int(np.clip(self.k + dk, 0, self.n - 1))
        self.zeit = self.t[k]
        self._zeichne(k)

    def _an_anfang(self, _=None):
        self._anhalten()
        self._gehe_zu_zeit(self.t[0])

    def _ans_ende(self, _=None):
        self._anhalten()
        self._gehe_zu_zeit(self.t[-1])

    def _slider_bewegt(self, wert):
        if not self._slider_intern:
            self.zeit = wert
            k = int(np.clip(np.searchsorted(self.t, wert, side="right") - 1, 0, self.n - 1))
            self._slider_intern = True
            self._zeichne(k)
            self._slider_intern = False

    def _option(self, label):
        self.zeige_weg, self.zeige_spur, self.mit_position = self.optionen.get_status()
        if label == "Position verwenden":
            self._setze_grenzen()
            self.fig.canvas.draw_idle()  # Achsen ändern sich -> Hintergrund neu
        self._zeichne(self.k)

    def _taste(self, event):
        aktionen = {" ": self._play_pause, "right": lambda: self._schritt(1), "left": lambda: self._schritt(-1),
                    "r": self._rueckwaerts, "home": self._an_anfang, "end": self._ans_ende,
                    "v": self._startansicht}
        if event.key in aktionen:
            aktionen[event.key]()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", nargs="?", default=STANDARD_CSV, help=f"Messdatei (Standard: {STANDARD_CSV.name})")
    parser.add_argument("--gyro-einheit", choices=["rad", "deg"], default="rad",
                        help="Einheit der Gyro-Spalten in der CSV (Standard: rad/s)")
    parser.add_argument("--weg", choices=["hochpass", "roh"], default="hochpass",
                        help="Position driftkorrigiert (Standard) oder rohe Doppelintegration")
    parser.add_argument("--speichern", action="store_true", help="Übersichtsplot zusätzlich als PNG speichern")
    args = parser.parse_args()

    d = auswerten(args.csv, args.gyro_einheit, args.weg)
    fig = uebersicht(d)
    if args.speichern:
        ziel = Path(args.csv).with_suffix(".png")
        fig.savefig(ziel, dpi=150)
        print(f"Übersicht gespeichert: {ziel}")
    viewer = Viewer(d)  # Referenz halten, sonst räumt Python Timer und Knöpfe weg
    plt.show()
    return viewer


if __name__ == "__main__":
    main()
