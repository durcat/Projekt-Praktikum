"""Live-3D-Ansicht: das Board auf dem Bildschirm bewegt sich in Echtzeit mit dem echten,
mit Lage UND Position im Raum.

    python imu_live.py                     # nur anschauen
    python imu_live.py messung.csv         # anschauen und gleichzeitig aufnehmen
    python imu_live.py --rate 416          # z. B. auf dem Mac, falls Lücken gemeldet werden

Ablauf: Board ruhig hinlegen, USB-Buchse zeigt von dir weg, Programm starten.
Sobald es 1 s ruhig lag (Gyro-Kalibrierung), folgt das 3D-Board jeder Bewegung.
Die Kamera schaut von hinten in Richtung USB-Buchse, wie du auf das Board.
Der Raum wächst automatisch mit, je weiter du dich mit dem Board bewegst.

Tasten im Fenster:
    v           Kamera zurück hinter das Board
    n           Neuer Nullpunkt: Board wieder in die Mitte, Weg löschen, Raum
                wieder klein, "vorne" = wohin die USB-Buchse jetzt zeigt
    w           Weg an/aus
    Leertaste   Anzeige einfrieren / weiter (Messung und Aufnahme laufen weiter)
    Maus        Ansicht drehen
    Fenster schließen beendet (mit Zusammenfassung und Akkustand)

Wie die Position entsteht (und wo ihre Grenzen sind): Die Beschleunigung wird mit
der Lage in Raumrichtungen gedreht, die Schwerkraft abgezogen und zweimal
integriert. Schon 1° Lagefehler sind 0.17 m/s² Fehlbeschleunigung, nach 2 s also
~30 cm Fehler. Deshalb die Ruhe-Korrektur (ZUPT): Sobald das Board kurz still ist,
muss die Geschwindigkeit 0 sein. Was sie stattdessen ist, ist der aufgelaufene
Fehler, und der wird über den ganzen Bewegungsabschnitt herausgerechnet, auch
rückwirkend am gezeichneten Weg. Während einer Bewegung kann die Position also
etwas wegdriften und springt beim Anhalten an die richtige Stelle.

Dauert eine Bewegung länger als 4 s ohne Pause, wird die Position begrenzt (sonst
lief sie in einer echten Aufnahme nach 30 s auf über 30 m weg): Sie zeigt dann das
Hin und Her, driftet aber nicht mehr weg. Das Gyro wird in jeder Ruhephase
nachkalibriert, damit sich das Board in Ruhe nicht langsam weiterdreht.

Was man erwarten kann (simuliert mit den gemessenen Sensorfehlern):
    zügig 30 cm, dann ablegen          -> ~29.5 cm
    20 cm nach oben                    -> ~20.2 cm
    3 s in der Hand gehalten (Zittern) -> ~1 cm Drift
    langsam 20 cm in 3 s               -> ~15 cm (sehr langsame Bewegungen sieht ein
                                          Beschleunigungssensor kaum)
Mit echten Aufnahmen (80-110 s, viel in der Hand bewegt): Position bleibt unter
1 m, Drehen in Ruhe < 0.1 °/s.
Am genauesten: zügig bewegen und zwischendurch kurz still halten oder ablegen.
"""
import argparse
import math
import queue
import time
from collections import deque

import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from scipy.spatial.transform import Rotation

from ble_empfang import STATUS_TEXTE
from imu_3d_viewer import (BOARD_B, BOARD_H, BOARD_L, FARBE_X, FARBE_Y, FARBE_Z, USB_RICHTUNG, LageFilter,
                           achse, montage, quader)
from imu_stream import (ACC_BEREICHE, GYRO_BEREICHE, KOPFUEBER, RATEN, CsvSchreiber, akku_text,
                        starte_im_hintergrund)

FENSTER_S = 5.0     # Zeitreihen rechts: so viele Sekunden zurück
WEG_S = 120.0       # so viele Sekunden Weg werden gezeichnet
WEG_HZ = 100        # Weg mit dieser Rate speichern (reicht fürs Auge)
RAUM_MIN_CM = 5.0   # kleinster Raum: ±5 cm um die Mitte
RAUM_MAX_CM = 100.0  # größter Raum, darüber wandert er mit dem Board
RAUM_WEG_S = 15.0   # der Raum richtet sich nach dem Weg der letzten 15 s
RAUM_SCHRUMPF_S = 2.0
RAUM_RESERVE = 1.3   # so viel größer als nötig, damit nicht bei jeder Bewegung neu gezoomt wird
GYRO_NACHFUEHREN_S = 3.0  # Zeitkonstante, mit der der Gyro-Rest in Ruhe nachgeführt wird
BILD_MS = 20        # Bildtakt (50 Bilder/s angestrebt)
MAX_PUNKTE = 1500   # pro Zeitreihen-Linie gezeichnet


class Verlauf:
    """Die letzten Sekunden einer Größe (Zeit + Spalten), feste Länge, älteste fallen raus."""

    def __init__(self, laenge, spalten=3):
        self.t = np.full(laenge, np.nan)
        self.w = np.full((laenge, spalten), np.nan)

    def anhaengen(self, t, w):
        n = min(len(t), len(self.t))
        self.t[:-n], self.w[:-n] = self.t[n:], self.w[n:]
        self.t[-n:], self.w[-n:] = t[-n:], w[-n:]

    def leeren(self):
        self.t[:] = np.nan
        self.w[:] = np.nan


class Stillstand:
    """Erkennt, ob das Board still liegt, kausal über ein gleitendes Fenster.

    Eine Bewegung lässt sich nur an Beschleunigung und Drehung erkennen, und mitten
    in einer gleichmäßigen Bewegung ist die Beschleunigung kurz null, wie in Ruhe.
    Der Unterschied: In Ruhe bleibt sie über eine Weile null, in Bewegung läuft sie
    durch null hindurch. Deshalb zählt nicht ein einzelner Wert, sondern das Fenster:

    streng (für die Ruhe-Korrektur): im ganzen Fenster lineare Beschleunigung (ohne
        Schwerkraft, Raumrichtungen) betragsmäßig < A_STRENG, ihre Schwankung je Achse
        < SPANNE und Drehrate < W_STRENG. Vorher 50 ms geglättet gegen Sensorrauschen.
    locker (in der Hand gehalten, leichtes Zittern): < A_LOCKER, Schwankung
        < SPANNE_LOCKER und < W_LOCKER. Die Schwankungsgrenze ist wichtig: mitten in
        einer zügigen Bewegung läuft die Beschleunigung schnell durch null (große
        Schwankung im Fenster), das darf nicht als "gehalten" gelten.
    ausrichten: Schwankung < SPANNE und Drehrate < W_STRENG seit mindestens AUSRICHTEN_S,
        egal wie groß die Beschleunigung ist. Dann darf der Lagefilter voll zur
        Schwerkraft ziehen. So wird nach einer Bewegung der kleine Lagefehler weggeregelt,
        danach ist die lineare Beschleunigung in Ruhe praktisch null. Erst das erlaubt die
        niedrige Schwelle A_STRENG, mit der auch langsame Bewegungen erkannt werden.
        Warum die Mindestdauer: Eine langsame, gleichmäßige Beschleunigung sieht für den
        Beschleunigungssensor genauso aus wie eine leichte Schräglage. Würde der Filter
        sofort nachregeln, würde er die Bewegung als Kippung "wegerklären". Bei echten
        Handbewegungen ändert sich die Beschleunigung aber nach spätestens ~0.5 s.
    """

    FENSTER_S = 0.3
    GLAETTEN_S = 0.05
    A_STRENG, SPANNE, W_STRENG = 0.08, 0.04, 0.1   # m/s², m/s², rad/s
    A_LOCKER, SPANNE_LOCKER, W_LOCKER = 0.5, 0.3, 0.4
    AUSRICHTEN_S = 0.6

    def __init__(self, odr):
        self.n = max(3, int(self.FENSTER_S * odr))
        self.s = max(1, int(self.GLAETTEN_S * odr))
        self._a = np.zeros((self.n + self.s, 3))  # Vorgeschichte: Start nach Kalibrierung = Ruhe
        self._w = np.zeros(self.n)
        self._flach_n = self._noetig_ausrichten = int(self.AUSRICHTEN_S * odr)
        self.ausrichten = True  # Zustand der letzten Probe, für den Lagefilter im nächsten Block

    def pruefe(self, a_lin, w_betrag):
        """Liefert (streng, locker) als bool-Arrays je Probe."""
        k = len(a_lin)
        a = np.concatenate([self._a, a_lin])
        w = np.concatenate([self._w, w_betrag])
        self._a, self._w = a[-(self.n + self.s):], w[-self.n:]
        summe = np.cumsum(np.vstack([np.zeros((1, 3)), a]), axis=0)
        glatt = (summe[self.s:] - summe[:-self.s]) / self.s          # gleitendes Mittel, kausal
        fenster = np.lib.stride_tricks.sliding_window_view(glatt[-(k + self.n - 1):], self.n, axis=0)
        a_max = np.abs(fenster).max(axis=(1, 2))
        spanne = (fenster.max(axis=2) - fenster.min(axis=2)).max(axis=1)
        w_max = np.lib.stride_tricks.sliding_window_view(w[-(k + self.n - 1):], self.n).max(axis=1)
        flach = (spanne < self.SPANNE) & (w_max < self.W_STRENG)
        streng = flach & (a_max < self.A_STRENG)
        locker = (a_max < self.A_LOCKER) & (spanne < self.SPANNE_LOCKER) & (w_max < self.W_LOCKER)
        for f in flach.tolist():
            self._flach_n = self._flach_n + 1 if f else 0
        self.ausrichten = bool(streng[-1]) or self._flach_n >= self._noetig_ausrichten
        return streng, locker


class Wegschaetzer:
    """Position aus der linearen Beschleunigung, Probe für Probe, mit Ruhe-Korrektur (ZUPT).

    Endet eine Bewegung (Stillstand streng erkannt), ist die Geschwindigkeit, die
    dann noch übrig ist, reiner Integrationsfehler. Er wird als linear über den
    Abschnitt aufgelaufen angenommen und abgezogen: an der Stelle s Sekunden nach
    Bewegungsbeginn um v_ende * s² / (2 T). Ist das Board nur "locker" still (in der
    Hand gehalten), wird die Geschwindigkeit gedämpft, damit die Position nicht
    davonläuft.

    Die Dämpfung ist ein Kompromiss, denn eine langsame gleichmäßige Bewegung und
    Zittern in der Hand sehen für den Sensor ähnlich aus. Simuliert (3 s Zittern
    bzw. 20 cm in 3 s):  0.4 s -> 0.6 cm Drift, langsame Bewegung fast verschluckt;
    3 s -> ~4 cm Drift, 17 von 20 cm;  ohne -> 6 cm Drift, 22 von 20 cm.
    Zügige Bewegungen (30 cm in 1.5 s -> 29 cm) betrifft das kaum.
    """

    DAEMPFUNG_S = 3.0  # Zeitkonstante der Dämpfung

    # Lange Bewegung ohne Pause: Am Board gemessen lief die Position bei 30 s Bewegung
    # in der Hand auf über 30 m weg (große Drehungen -> Lagefehler von einigen Grad ->
    # Fehlbeschleunigung). Nach LANG_S wird deshalb begrenzt: Geschwindigkeit und
    # Abstand zum Anker (Position bei Beginn des Modus) klingen ab. Die Position zeigt
    # dann das Hin und Her um den Anker, aber kein Wegdriften mehr.
    LANG_S = 4.0
    TAU_V_LANG = 0.7
    TAU_P_LANG = 2.0

    def __init__(self):
        self.v = [0.0, 0.0, 0.0]
        self.p = [0.0, 0.0, 0.0]  # m, Welt-Koordinaten (z = oben)
        self.in_ruhe = True
        self.lang = False
        self._anker = None
        self._t0 = 0.0
        self.korrektur = None  # (t0, T, v_ende) nach Ende einer Bewegung, Aufrufer übernimmt

    def schritt(self, a, t, dt, streng, locker):
        if self.in_ruhe:
            if streng or dt == 0:
                return
            self.in_ruhe, self._t0, self.v, self.lang = False, t - dt, [0.0, 0.0, 0.0], False
        v, p = self.v, self.p
        v[0] += a[0] * dt; v[1] += a[1] * dt; v[2] += a[2] * dt
        if locker and not streng:
            f = math.exp(-dt / self.DAEMPFUNG_S)
            v[0] *= f; v[1] *= f; v[2] *= f
        if not self.lang and t - self._t0 > self.LANG_S:
            self.lang, self._anker = True, list(p)
        if self.lang:
            f = math.exp(-dt / self.TAU_V_LANG)
            v[0] *= f; v[1] *= f; v[2] *= f
        p[0] += v[0] * dt; p[1] += v[1] * dt; p[2] += v[2] * dt
        if self.lang:
            f, k = math.exp(-dt / self.TAU_P_LANG), self._anker
            p[0] = k[0] + (p[0] - k[0]) * f; p[1] = k[1] + (p[1] - k[1]) * f; p[2] = k[2] + (p[2] - k[2]) * f
        if streng:  # Bewegung zu Ende
            if not self.lang:  # Fehler über den Abschnitt herausrechnen (nur ohne Begrenzung sinnvoll)
                dauer = t - self._t0
                for i in range(3):
                    p[i] -= v[i] * dauer / 2
                self.korrektur = (self._t0, dauer, tuple(v))
            self.v, self.in_ruhe = [0.0, 0.0, 0.0], True

    @staticmethod
    def versatz(t, t0, dauer, v_ende):
        """Korrektur für Punkte zu den Zeiten t (Array) eines beendeten Abschnitts, in m."""
        s = np.clip(np.asarray(t) - t0, 0, dauer)
        return (s * s / (2 * dauer))[:, None] * np.asarray(v_ende)


class LiveAnsicht:
    def __init__(self, strom, daten, csv=None):
        self.strom, self.daten, self.status, self.csv = strom, daten, strom.status_schlange, csv
        self.filter = None
        self.weg = None
        self.lage = Rotation.identity()
        self.pos_cm = np.zeros(3)
        self.euler_jetzt = np.zeros(3)
        self.t_jetzt = 0.0
        self._t_letzt = self._idx_letzt = self._w_letzt = None
        self.eingefroren = False
        self.zeige_weg = True
        self.meldung = "Suche Board ..."
        self._eingang = deque()  # (Uhrzeit, Proben) für die Live-Rate
        self.gyro_rest = np.zeros(3)  # in Ruhe nachgeführter Rest-Offset des Gyros (rad/s)
        self._raum_klein_seit = None

        laenge = int(FENSTER_S * strom.odr * 1.1)
        self.verlauf = {n: Verlauf(laenge) for n in ("acc", "gyr", "lage", "pos")}
        self._weg_alle = max(1, round(strom.odr / WEG_HZ))
        self.weg_t = deque(maxlen=int(WEG_S * WEG_HZ))
        self.weg_p = deque(maxlen=int(WEG_S * WEG_HZ))  # cm
        self.raum_p = deque(maxlen=int(RAUM_WEG_S * WEG_HZ))  # kürzerer Weg nur für die Raumgröße
        self._weg_zaehler = 0

        # Board-Modell in cm, im Sensor-System
        ecken, self.flaechen = quader(BOARD_L / 10, BOARD_B / 10, BOARD_H / 10)
        usb_ecken, _ = quader(0.4, 0.9, 0.3)
        usb_ecken += [BOARD_L / 20 - 0.2 + 0.16, 0, BOARD_H / 10]
        m = montage(KOPFUEBER)
        self.ecken_basis, self.usb_basis = m.apply(ecken), m.apply(usb_ecken)
        self.usb_vektor = achse(USB_RICHTUNG)

        self._baue_fenster()
        self._raum_zuruecksetzen()

    # --- Fenster ----------------------------------------------------------
    def _baue_fenster(self):
        self.fig = plt.figure(figsize=(15, 8.5))
        self.fig.canvas.manager.set_window_title("IMU live")
        self.ax3 = self.fig.add_axes([0.0, 0.02, 0.6, 0.96], projection="3d")
        self.ax3.set_box_aspect((1, 1, 1))
        self.ax3.set_xlabel("x [cm]")
        self.ax3.set_ylabel("y [cm]")
        self.ax3.set_zlabel("z [cm] (oben)")

        self.board = Poly3DCollection([], facecolors="#2e7d32", edgecolors="k", linewidths=0.6, alpha=0.95)
        self.usb = Poly3DCollection([], facecolors="#9e9e9e", edgecolors="k", linewidths=0.5)
        self.ax3.add_collection3d(self.board)
        self.ax3.add_collection3d(self.usb)
        self.pfeile = [self.ax3.plot([], [], [], color=f, lw=2.5)[0] for f in (FARBE_X, FARBE_Y, FARBE_Z)]
        self.weg_linie, = self.ax3.plot([], [], [], color="#ff7f0e", lw=1.5, label="Weg")
        self.punkt, = self.ax3.plot([], [], [], "o", color="#ff7f0e", ms=4)
        self.boden, = self.ax3.plot([], [], [], color="0.6", lw=1, ls=":", label="Lot zum Boden")
        for farbe, a in zip((FARBE_X, FARBE_Y, FARBE_Z), "xyz"):
            usb = f" (USB-Buchse bei {USB_RICHTUNG})" if USB_RICHTUNG[1] == a else ""
            self.ax3.plot([], [], color=farbe, lw=2.5, label=f"Sensor +{a}{usb}")
        self.ax3.legend(loc="lower left", fontsize=8)
        self.info = self.ax3.text2D(0.02, 0.98, "", transform=self.ax3.transAxes, va="top",
                                    family="monospace", fontsize=9)
        self.hinweis = self.ax3.text2D(0.5, 0.55, "", transform=self.ax3.transAxes, ha="center",
                                       fontsize=13, color="#b71c1c")

        # Zeitreihen rechts: feste Achse "Sekunden vor jetzt", damit nur die Linien neu müssen
        self.linien, self.achsen = {}, {}
        reihen = [("acc", "a (Board) [m/s²]", 20), ("gyr", "ω (Board) [rad/s]", 5),
                  ("lage", "Lage [°]", 180), ("pos", "Position [cm]", 5)]
        hoehe = 0.205
        for j, (name, label, grenze) in enumerate(reihen):
            ax = self.fig.add_axes([0.655, 0.765 - j * (hoehe + 0.03), 0.33, hoehe])
            ax.set_xlim(-FENSTER_S, 0)
            ax.set_ylim(-grenze, grenze)
            ax.set_ylabel(label, fontsize=8)
            ax.tick_params(labelsize=7)
            ax.grid(alpha=0.3)
            if j < len(reihen) - 1:
                ax.tick_params(labelbottom=False)
            namen = ["Rollen", "Nicken", "Gieren"] if name == "lage" else ["x", "y", "z"]
            self.linien[name] = [ax.plot([], [], color=f, lw=1, label=n)[0]
                                 for f, n in zip((FARBE_X, FARBE_Y, FARBE_Z), namen)]
            ax.legend(loc="upper left", fontsize=7, ncol=3, frameon=False)
            self.achsen[name] = ax
        ax.set_xlabel("Sekunden vor jetzt", fontsize=8)

        # Blitting: Hintergrund (Achsen, Gitter, Beschriftung) nur bei Bedarf komplett zeichnen,
        # pro Bild nur die beweglichen Teile darüber
        self._animiert = [self.board, self.usb, *self.pfeile, self.weg_linie, self.punkt, self.boden,
                          self.info, self.hinweis, *[l for ls in self.linien.values() for l in ls]]
        for a in self._animiert:
            a.set_animated(True)
        self._hintergrund = None
        self.fig.canvas.mpl_connect("draw_event", self._nach_neuzeichnen)
        self.fig.canvas.mpl_connect("key_press_event", self._taste)
        self.fig.canvas.mpl_connect("close_event", self._beenden)
        for name in ("keymap.save", "keymap.forward", "keymap.back", "keymap.home", "keymap.xscale"):
            plt.rcParams[name] = [k for k in plt.rcParams[name] if k not in ("s", "v", "n", "w")]

        self.timer = self.fig.canvas.new_timer(interval=BILD_MS)
        self.timer.add_callback(self._tick)
        self.timer.start()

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

    def _startansicht(self):
        """Kamera hinter das Board, Blick in die Richtung, in die die USB-Buchse gerade zeigt."""
        u = self.lage.apply(self.usb_vektor)
        if np.hypot(u[0], u[1]) > 0.3:
            self.ax3.view_init(elev=25, azim=np.degrees(np.arctan2(u[1], u[0])) + 180)
        self.fig.canvas.draw_idle()

    # --- Raum (3D-Achsen) ---------------------------------------------------
    def _raum_setzen(self, mitte, r):
        """Würfel ±r um die Mitte. Das Board wird ab einer gewissen Raumgröße
        vergrößert gezeichnet, sonst wäre es nur noch ein Punkt."""
        self.raum_mitte, self.raum_r = np.asarray(mitte, float), float(r)
        for setze, m in zip((self.ax3.set_xlim, self.ax3.set_ylim, self.ax3.set_zlim), self.raum_mitte):
            setze(m - r, m + r)
        self.massstab = max(1.0, 0.25 * r / (BOARD_L / 10))
        self.ecken, self.usb_ecken = self.ecken_basis * self.massstab, self.usb_basis * self.massstab
        self.pfeil_l = 0.8 * BOARD_L / 10 * self.massstab
        self.fig.canvas.draw_idle()  # Achsen haben sich geändert -> Hintergrund neu

    def _raum_zuruecksetzen(self):
        self._raum_klein_seit = None
        self._raum_setzen(np.zeros(3), RAUM_MIN_CM)

    def _raum_anpassen(self):
        """Raum passend zum Weg der letzten RAUM_WEG_S Sekunden.

        Wächst sofort, wenn das Board an den Rand kommt (mit Reserve, damit nicht
        ständig neu gezeichnet werden muss), schrumpft wieder, wenn der Weg seit
        RAUM_SCHRUMPF_S nur noch einen kleinen Teil einnimmt. Höchstens ±RAUM_MAX_CM,
        darüber hinaus wandert der Raum mit dem Board mit.
        """
        punkte = np.vstack([self.pos_cm, *self.raum_p]) if self.raum_p else self.pos_cm[None]
        rand = 1.2 * self.pfeil_l
        unten, oben = punkte.min(axis=0), punkte.max(axis=0)
        noetig = (oben - unten).max() / 2 + rand
        r_neu = min(RAUM_MAX_CM, max(RAUM_MIN_CM, RAUM_RESERVE * noetig))
        m, r, p = self.raum_mitte, self.raum_r, self.pos_cm
        draussen = np.any(np.abs(p - m) > r - rand)
        if draussen:
            mitte = (unten + oben) / 2 if noetig <= RAUM_MAX_CM else p
            self._raum_klein_seit = None
            self._raum_setzen(mitte, r_neu)
        elif noetig < 0.35 * r and r > RAUM_MIN_CM:
            if self._raum_klein_seit is None:
                self._raum_klein_seit = self.t_jetzt
            elif self.t_jetzt - self._raum_klein_seit > RAUM_SCHRUMPF_S:
                self._raum_klein_seit = None
                self._raum_setzen((unten + oben) / 2, r_neu)
        else:
            self._raum_klein_seit = None

    # --- Daten ------------------------------------------------------------
    def _statusmeldungen(self):
        while True:
            try:
                text = self.status.get_nowait()
            except queue.Empty:
                return
            art, _, rest = text.partition(",")
            if art == "start":
                self.meldung = "Kalibriere Gyro: Board ruhig liegen lassen ..."
                if self.csv:
                    self.csv.kommentar(f"board,{rest}")
            elif art == "gyro_offset_rad_s":
                self.meldung = "läuft"
                if self.csv:
                    self.csv.kommentar(text)
            elif art == "verbunden":
                self.meldung = "verbunden, starte Messung ..."
            elif art == "ueberlauf":
                self.meldung = f"Funk kam nicht hinterher, {rest} Proben fehlen"
            elif art in STATUS_TEXTE:
                self.meldung = STATUS_TEXTE[art].format(rest)
            else:
                self.meldung = text
            print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)

    def _verarbeite(self, b):
        if self.csv:
            self.csv.block(b)
        if self.filter is None:
            self._neuer_nullpunkt(self.strom.acc_ruhe if self.strom.acc_ruhe is not None else b.acc[:20].mean(axis=0))
        self._eingang.append((time.monotonic(), len(b.idx)))

        # 1. Lage, Probe für Probe (Filter zieht in Ruhe stärker zur Schwerkraft)
        f, weg = self.filter, self.weg
        flach = self.stillstand.ausrichten
        gyr = b.gyr - self.gyro_rest
        acc_l, gyr_l, t_l, idx_l = b.acc.tolist(), gyr.tolist(), b.t.tolist(), b.idx.tolist()
        quats, dts = [], []
        for a, w, t, i in zip(acc_l, gyr_l, t_l, idx_l):
            if self._idx_letzt is None or i != self._idx_letzt + 1:
                dt, w_mitte = 0.0, w  # über Lücken nicht integrieren (Werte dort unbekannt)
            else:
                dt = t - self._t_letzt
                v = self._w_letzt
                w_mitte = (0.5 * (v[0] + w[0]), 0.5 * (v[1] + w[1]), 0.5 * (v[2] + w[2]))
            f.schritt(a, w_mitte, dt, flach)
            quats.append(f.quat_xyzw)
            dts.append(dt)
            self._t_letzt, self._idx_letzt, self._w_letzt = t, i, w
        lagen = Rotation.from_quat(quats)
        euler = lagen.as_euler("xyz", degrees=True)

        # 2. Lineare Beschleunigung in Raumrichtungen, Stillstand, Position
        a_lin = lagen.apply(b.acc) - [0, 0, f.g_ref]
        streng, locker = self.stillstand.pruefe(a_lin, np.linalg.norm(gyr, axis=1))
        if streng.any():
            # In Ruhe muss das Gyro 0 zeigen: Rest langsam nachführen (Zeitkonstante
            # GYRO_NACHFUEHREN_S), so verschwindet das Wegdrehen nach ein paar Sekunden Ruhe
            anteil = min(1.0, streng.sum() / self.strom.odr / GYRO_NACHFUEHREN_S)
            self.gyro_rest += anteil * gyr[streng].mean(axis=0)
        positionen = []
        for a, t, dt, s, lo in zip(a_lin.tolist(), t_l, dts, streng.tolist(), locker.tolist()):
            weg.schritt(a, t, dt, s, lo)
            if weg.korrektur:
                self._korrigiere(*weg.korrektur, t_l[:len(positionen)], positionen)
                weg.korrektur = None
            positionen.append([weg.p[0] * 100, weg.p[1] * 100, weg.p[2] * 100])
            self._weg_zaehler += 1
            if self._weg_zaehler % self._weg_alle == 0:
                self.weg_t.append(t)
                self.weg_p.append(positionen[-1])
                self.raum_p.append(positionen[-1])
        pos = np.asarray(positionen)
        self.verlauf["acc"].anhaengen(b.t, b.acc)
        self.verlauf["gyr"].anhaengen(b.t, gyr)
        self.verlauf["lage"].anhaengen(b.t, euler)
        self.verlauf["pos"].anhaengen(b.t, pos)
        self.lage, self.euler_jetzt, self.t_jetzt, self.pos_cm = lagen[-1], euler[-1], b.t[-1], pos[-1]

    def _korrigiere(self, t0, dauer, v_ende, t_block, positionen_block):
        """Ruhe-Korrektur rückwirkend auf alles anwenden, was seit Bewegungsbeginn gespeichert ist."""
        cm = 100
        if positionen_block:  # die schon gerechneten Proben dieses Blocks
            d = Wegschaetzer.versatz(t_block, t0, dauer, v_ende) * cm
            for k, (dx, dy, dz) in enumerate(d):
                p = positionen_block[k]
                positionen_block[k] = [p[0] - dx, p[1] - dy, p[2] - dz]
        v = self.verlauf["pos"]
        sel = v.t >= t0
        if sel.any():
            v.w[sel] -= Wegschaetzer.versatz(v.t[sel], t0, dauer, v_ende) * cm
        k = len(self.weg_t) - 1
        while k >= 0 and self.weg_t[k] >= t0:  # gespeicherter Weg, von hinten
            d = Wegschaetzer.versatz([self.weg_t[k]], t0, dauer, v_ende)[0] * cm
            p = self.weg_p[k]
            self.weg_p[k] = [p[0] - d[0], p[1] - d[1], p[2] - d[2]]
            k -= 1

    def _neuer_nullpunkt(self, a):
        """Lage aus der Schwerkraft neu ansetzen (Kippung stimmt, Gieren wird 0),
        Position zurück in die Mitte, Weg und Raum zurücksetzen."""
        g = float(np.linalg.norm(a))
        # Schwache Schwerkraft-Korrektur in Bewegung: bei seitlicher Beschleunigung bleibt |a|
        # nahe g, der Filter würde sie sonst als Kippung deuten (gemessen: 1.4° bei 0.8 m/s²).
        # Das Gyro ist nach der Kalibrierung genau genug, in Ruhe wird voll korrigiert.
        self.filter = LageFilter(a, g, kp_bewegung=0.1)
        self.weg = Wegschaetzer()
        self.stillstand = Stillstand(self.strom.odr)
        x, y, z, w = self.filter.quat_xyzw
        self.lage = Rotation.from_quat([x, y, z, w])
        self.pos_cm = np.zeros(3)
        self.weg_t.clear()
        self.weg_p.clear()
        self.raum_p.clear()
        self.verlauf["pos"].leeren()
        self._raum_zuruecksetzen()
        self._startansicht()

    # --- Zeichnen ---------------------------------------------------------
    def _tick(self):
        self._statusmeldungen()
        while True:
            try:
                self._verarbeite(self.daten.get_nowait())
            except queue.Empty:
                break
        if self.eingefroren:
            return
        if self.filter is not None:
            self._raum_anpassen()
        self._zeitreihen_grenzen()
        self._aktualisiere()
        self._blitten()

    def _zeitreihen_grenzen(self):
        """Läuft eine Kurve aus dem Bild, die Achse vergrößern (braucht ein volles Neuzeichnen)."""
        neu = False
        for name, ax in self.achsen.items():
            if name == "lage":
                continue
            maximum = np.nanmax(np.abs(self.verlauf[name].w), initial=0)
            if maximum > ax.get_ylim()[1]:
                ax.set_ylim(-1.5 * maximum, 1.5 * maximum)
                neu = True
        if neu:
            self.fig.canvas.draw_idle()

    def _aktualisiere(self):
        bereit = self.filter is not None
        for a in (self.board, self.usb, *self.pfeile, self.weg_linie, self.punkt, self.boden):
            a.set_visible(bereit)
        self.weg_linie.set_visible(bereit and self.zeige_weg)
        self.hinweis.set_text("" if bereit else self.meldung)
        if not bereit:
            self.info.set_text("")
            return

        m = self.pos_cm
        ecken = self.lage.apply(self.ecken) + m
        usb = self.lage.apply(self.usb_ecken) + m
        self.board.set_verts([ecken[f] for f in self.flaechen])
        self.usb.set_verts([usb[f] for f in self.flaechen])
        for pfeil, a in zip(self.pfeile, np.eye(3)):
            pfeil.set_data_3d(*np.c_[m, m + self.lage.apply(a * self.pfeil_l)])
        if self.weg_p:
            weg = np.asarray(self.weg_p)
            weg = np.vstack([weg[:: max(1, len(weg) // 2000)], m])
            self.weg_linie.set_data_3d(*weg.T)
        self.punkt.set_data_3d([m[0]], [m[1]], [m[2]])
        boden_z = self.raum_mitte[2] - self.raum_r
        self.boden.set_data_3d([m[0], m[0]], [m[1], m[1]], [m[2], boden_z])

        for name, linien in self.linien.items():
            v = self.verlauf[name]
            schritt = max(1, len(v.t) // MAX_PUNKTE)
            x = v.t[::schritt] - self.t_jetzt
            for i, linie in enumerate(linien):
                linie.set_data(x, v.w[::schritt, i])

        jetzt = time.monotonic()
        while self._eingang and jetzt - self._eingang[0][0] > 1.0:
            self._eingang.popleft()
        rate = sum(n for _, n in self._eingang)
        r, p, y = self.euler_jetzt
        akku = akku_text(*self.strom.akku) if self.strom.akku else "Akku: -"
        zustand = ("Ruhe" if self.weg.in_ruhe else
                   "lange Bewegung: Position begrenzt, kurz still halten" if self.weg.lang else "Bewegung")
        vergroessert = f"   (Board {self.massstab:.1f}x vergrößert)" if self.massstab > 1.05 else ""
        self.info.set_text(
            f"{self.meldung}{'   [eingefroren]' if self.eingefroren else ''}\n"
            f"Rollen {r:7.1f}°  Nicken {p:7.1f}°  Gieren {y:7.1f}°\n"
            f"Position {m[0]:7.1f} {m[1]:7.1f} {m[2]:7.1f} cm   {zustand}\n"
            f"Raum ±{self.raum_r:.0f} cm{vergroessert}\n"
            f"t = {self.t_jetzt:7.1f} s   {rate:4d} Proben/s   verloren {self.strom.verloren}\n"
            f"{akku}" + (f"\nAufnahme: {self.csv.pfad}" if self.csv else ""))

    # --- Bedienung --------------------------------------------------------
    def _taste(self, event):
        if event.key == "v":
            self._startansicht()
        elif event.key == "n" and self.filter is not None:
            a = self.verlauf["acc"].w[-max(1, int(0.1 * self.strom.odr)):]
            self._neuer_nullpunkt(np.nanmean(a, axis=0))
        elif event.key == "w":
            self.zeige_weg = not self.zeige_weg
        elif event.key == " ":
            self.eingefroren = not self.eingefroren
            self._aktualisiere()
            self._blitten()

    def _beenden(self, _event):
        self.timer.stop()
        self.strom.stop()
        self.strom.thread.join(timeout=5)
        while True:  # was noch unterwegs war, landet auch in der Aufnahme
            try:
                b = self.daten.get_nowait()
            except queue.Empty:
                break
            if self.csv:
                self.csv.block(b)
        s = self.strom
        print("\n--- Zusammenfassung ---")
        if s.proben:
            print(f"{s.proben} Proben, Sensorrate gemessen {s.zeit.odr:.2f} Hz, verloren {s.verloren}, "
                  f"FIFO-Überläufe {s.ueberlaeufe}")
            if s.uebersteuert:
                print(f"!! Übersteuert auf {', '.join(s.uebersteuert)}: größeren Messbereich wählen")
        print(akku_text(*s.akku) if s.akku else "Akku: keine Meldung vom Board")
        if self.csv:
            self.csv.schliessen(s)
            print(f"Gespeichert in {self.csv.pfad}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", nargs="?", help="gleichzeitig als CSV aufnehmen (für imu_3d_viewer.py)")
    parser.add_argument("--rate", type=int, choices=RATEN, default=833, help="Abtastrate in Hz (Standard 833)")
    parser.add_argument("--acc-bereich", type=int, choices=ACC_BEREICHE, default=16, help="±g (Standard 16)")
    parser.add_argument("--gyro-bereich", type=int, choices=GYRO_BEREICHE, default=2000, help="±°/s (Standard 2000)")
    args = parser.parse_args()

    strom, daten = starte_im_hintergrund(odr=args.rate, acc_g=args.acc_bereich, gyro_dps=args.gyro_bereich)
    ansicht = LiveAnsicht(strom, daten, CsvSchreiber(args.csv) if args.csv else None)
    plt.show()
    return ansicht


if __name__ == "__main__":
    main()
