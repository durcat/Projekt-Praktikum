"""Der Wackelstein als physikalisches Modell.

Hier steht alles, was den Stein selbst beschreibt und was messen.py und
auswerten.py gemeinsam brauchen:

  * Masse, Schwerpunkt und Trägheitstensor aus dem Fusion-Modell (wackelstein_v6),
    je nach Länge der Eisenstäbe
  * die Form der Unterseite (halbes Ellipsoid) und daraus der Kontaktpunkt
  * Lage (Kipp-, Roll- und Drehwinkel) und Position aus den Sensordaten
  * Energien und die Bewegungsgleichungen nach Garcia & Hubbard (1988)

Die Gleichungsnummern beziehen sich auf Garcia & Hubbard, Proc. R. Soc. Lond. A 418,
165-197 (1988), so wie sie in der Ausarbeitung (Einlage 2) zitiert sind.

Körpersystem, wie im Fusion-Modell:
  Ursprung  Mitte der flachen Oberseite
  x         lange Achse, von Spitze zu Spitze. +x zeigt zu der Spitze, die der
            USB-Buchse des Boards gegenüberliegt
  y         Querachse, von Seite zu Seite
  z         senkrecht zur Oberseite nach oben (die Wölbung liegt bei z < 0)

Gerechnet wird in SI-Einheiten (kg, m, s, rad). Die Tabellen sind in den Einheiten
von Fusion abgeschrieben (g, mm, g·cm²) und werden beim Laden umgerechnet.
"""
import math
from dataclasses import dataclass

import numpy as np
from scipy.integrate import cumulative_trapezoid, solve_ivp
from scipy.linalg import eigh
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.spatial.transform import Rotation

G = 9.81  # Fallbeschleunigung in m/s²

# Unterseite: halbes Ellipsoid x²/A² + y²/B² + z²/C² = 1 mit z <= 0.
# Fusion-Parameter a_halb, b_halb und Tiefe.
HALBACHSEN_MM = (81.25, 19.5, 19.5)

# Wo der IMU-Chip im Stein sitzt. Angenommen ist die Mitte der Tasche "Sensor+Akku"
# (x -16,5...16,5, y -10...10, z -14,6...-1,6 mm). Geht nur in die Position ein,
# und auch da kaum, weil der Schwerpunkt nur wenige mm daneben liegt.
SENSOR_MM = (0.0, 0.0, -8.1)

# Trägheitsdaten aus Fusion (wackelstein_v6, Auswertung vom 12.11.2026, ergebnisse.csv).
# Gesamtkörper aus PLA-Stein, zwei Stahlzylindern und Sensor+Akku.
# Je Länge h der Eisenstäbe in mm: Masse in g, Schwerpunkthöhe z_S in mm und der
# Trägheitstensor im Schwerpunkt in g·cm². J_xz und J_yz sind null, weil der Stein bei
# einer halben Drehung um z in sich übergeht. Der Schwerpunkt liegt auf der z-Achse.
#     h:  (m,       z_S,      J_xx,      J_yy,      J_zz,     J_xy)
FUSION_TABELLE = {
    10: (86.7433, -7.1423,  82.3946, 1277.6649, 1323.1490, 27.7203),
    11: (87.9999, -7.0331,  83.6500, 1302.7965, 1348.0870, 31.0378),
    12: (89.2565, -6.9130,  85.0841, 1328.1067, 1373.0249, 34.3554),
    13: (90.5132, -6.7823,  86.7140, 1353.6127, 1397.9629, 37.6729),
    14: (91.7698, -6.6415,  88.5564, 1379.3312, 1422.9009, 40.9904),
    15: (93.0264, -6.4910,  90.6272, 1405.2781, 1447.8388, 44.3079),
    16: (94.2831, -6.3312,  92.9420, 1431.4690, 1472.7768, 47.6254),
    17: (95.5397, -6.1624,  95.5156, 1457.9187, 1497.7148, 50.9430),
    18: (96.7964, -5.9850,  98.3628, 1484.6420, 1522.6527, 54.2605),
    19: (98.0530, -5.7994, 101.4976, 1511.6529, 1547.5907, 57.5780),
    20: (99.3096, -5.6058, 104.9338, 1538.9652, 1572.5286, 60.8955),
}

# Die beiden Stahlzylinder. Gebraucht für Stablängen, die nicht in der Tabelle stehen:
# Sie stecken 10 mm tief im Stein und ragen um h - 10 mm oben heraus (wie in Fusion).
STAHL_DURCHMESSER_MM = 10.0
STAHL_DICHTE_G_CM3 = 8.0
STAHL_ORTE_MM = ((44.0, -6.0), (-44.0, 6.0))
BOHRUNG_TIEFE_MM = 10.0


@dataclass
class Stein:
    eisenstab_mm: float
    quelle: str               # woher der Tensor kommt
    masse: float              # kg
    schwerpunkt: np.ndarray   # m, im Körpersystem
    J: np.ndarray             # kg m², Trägheitstensor im Schwerpunkt
    halbachsen: np.ndarray    # m, (A, B, C) der Unterseite
    sensor: np.ndarray        # m, Ort des IMU-Chips

    @property
    def a(self):
        """Höhe des Schwerpunkts über dem Kontaktpunkt, wenn der Stein ruht."""
        return self.halbachsen[2] + self.schwerpunkt[2]

    @property
    def rho_x(self):
        """Krümmungsradius der Unterseite längs (beim Kippen von Spitze zu Spitze)."""
        return self.halbachsen[0] ** 2 / self.halbachsen[2]

    @property
    def rho_y(self):
        """Krümmungsradius der Unterseite quer (beim Rollen von Seite zu Seite)."""
        return self.halbachsen[1] ** 2 / self.halbachsen[2]

    @property
    def hauptmomente(self):
        """I1 <= I2 <= I3 in kg m²."""
        return np.linalg.eigvalsh(self.J)

    @property
    def kielwinkel_grad(self):
        """Winkel der Hauptachse e1 gegen die lange Achse x (tan 2φ = 2 J_xy / (J_xx - J_yy))."""
        J = self.J
        return np.degrees(0.5 * np.arctan(2 * J[0, 1] / (J[0, 0] - J[1, 1])))

    def parameter_gh(self):
        """Die dimensionslosen Größen aus Gl. (9). Im Paper ist Achse 1 die Kippachse
        (quer), Achse 2 die lange Achse und Achse 3 die Hochachse."""
        I1, I2, I3 = self.hauptmomente
        ma2 = self.masse * self.a ** 2
        return {"alpha": (I2 + ma2) / ma2, "beta": (I1 + ma2) / ma2, "gamma": I3 / ma2,
                "theta": self.a / self.rho_y, "phi": self.a / self.rho_x,
                "xi_grad": self.kielwinkel_grad}

    def kurztext(self):
        """Eine Zeile mit den wichtigsten Daten, z. B. für Plot-Untertitel."""
        I = self.hauptmomente * 1e7  # in g cm²
        return (f"M = {self.masse * 1e3:.1f} g, a = {self.a * 1e3:.2f} mm, "
                f"I₁/I₂/I₃ = {I[0]:.1f}/{I[1]:.1f}/{I[2]:.1f} g·cm², Kielwinkel {self.kielwinkel_grad:+.2f}°, "
                f"ρ_x = {self.rho_x * 1e3:.0f} mm, ρ_y = {self.rho_y * 1e3:.1f} mm")


def _zylinder(h_mm, x_mm, y_mm):
    """Masse (g), Schwerpunkt (cm) und Trägheitstensor bezogen auf den Ursprung (g·cm²)
    eines Stahlzylinders der Länge h, der 10 mm tief im Stein steckt."""
    radius = STAHL_DURCHMESSER_MM / 20
    laenge = h_mm / 10
    m = STAHL_DICHTE_G_CM3 * np.pi * radius ** 2 * laenge
    c = np.array([x_mm, y_mm, h_mm / 2 - BOHRUNG_TIEFE_MM]) / 10
    J = np.diag([m * (3 * radius ** 2 + laenge ** 2) / 12] * 2 + [m * radius ** 2 / 2])
    return m, c, J + m * (c @ c * np.eye(3) - np.outer(c, c))  # Steiner


def _steiner(m, s, J):
    """Verschiebt einen Tensor vom Schwerpunkt s in den Ursprung (oder mit -m zurück)."""
    return J + m * (s @ s * np.eye(3) - np.outer(s, s))


def _aus_tabelle(h):
    m, z_s, jxx, jyy, jzz, jxy = FUSION_TABELLE[h]
    J = np.array([[jxx, jxy, 0.0], [jxy, jyy, 0.0], [0.0, 0.0, jzz]])
    return m, np.array([0.0, 0.0, z_s / 10]), J  # g, cm, g·cm²


def _berechnet(h):
    """Für Längen außerhalb der Tabelle: Vom 10-mm-Eintrag die beiden 10-mm-Zylinder
    abziehen und zwei Zylinder der Länge h dazurechnen. Für 10...20 mm gibt das die
    Fusion-Werte bis auf 1e-7 g·cm² genau wieder."""
    m, s, J = _aus_tabelle(10)
    moment, J_ursprung = m * s, _steiner(m, s, J)
    for x, y in STAHL_ORTE_MM:
        m_alt, c_alt, J_alt = _zylinder(10, x, y)
        m_neu, c_neu, J_neu = _zylinder(h, x, y)
        m += m_neu - m_alt
        moment += m_neu * c_neu - m_alt * c_alt
        J_ursprung += J_neu - J_alt
    s = moment / m
    return m, s, _steiner(-m, s, J_ursprung)


def stein_fuer(eisenstab_mm):
    """Das Modell des Steins für eine Länge der Eisenstäbe in mm."""
    h = float(eisenstab_mm)
    if h.is_integer() and int(h) in FUSION_TABELLE:
        m, s, J = _aus_tabelle(int(h))
        quelle = "Fusion-Tabelle"
    else:
        m, s, J = _berechnet(h)
        quelle = "aus den Zylindermaßen berechnet (nicht in der Fusion-Tabelle)"
    return Stein(h, quelle, m / 1e3, s / 1e2, J * 1e-7,
                 np.array(HALBACHSEN_MM) / 1e3, np.array(SENSOR_MM) / 1e3)


# Kontaktpunkt und Energien

def kontaktpunkt(stein, u):
    """Punkt der Unterseite, der den Boden berührt, im Körpersystem.

    u ist die Senkrechte (nach oben) im Körpersystem, einzeln (3,) oder als Feld (N, 3). Beim Ellipsoid ist das der Punkt, an dem die Flächennormale genau
    nach unten zeigt: p = -D u / sqrt(u·D u) mit D = diag(A², B², C²).
    """
    D = stein.halbachsen ** 2
    Du = D * u
    return -Du / np.sqrt(np.sum(u * Du, axis=-1, keepdims=True))


def kontaktpunkt_ableitung(stein, u, u_punkt):
    """Wie schnell der Kontaktpunkt über die Unterseite wandert, wenn sich u mit u' ändert."""
    D = stein.halbachsen ** 2
    Du, Dup = D * u, D * u_punkt
    S = np.sqrt(np.sum(u * Du, axis=-1, keepdims=True))
    return -Dup / S + Du * np.sum(u * Dup, axis=-1, keepdims=True) / S ** 3


def senkrechte_aus_winkeln(kipp, roll):
    """Senkrechte im Körpersystem aus Kipp- und Rollwinkel in rad (so stehen sie in der CSV)."""
    ux, uy = np.sin(kipp), np.sin(roll)
    return np.stack([ux, uy, np.sqrt(np.clip(1 - ux ** 2 - uy ** 2, 0, 1))], axis=-1)


def energien(stein, u, w):
    """Energien des rollenden Steins aus der Senkrechten u und der Drehrate w
    (beide im Körpersystem, Form (N, 3)). Alles in J.

    Beim Rollen ohne Gleiten (Gl. 6) bewegt sich der Schwerpunkt mit v = r × w, r zeigt
    vom Schwerpunkt zum Kontaktpunkt. Die Lageenergie zählt ab der Ruhelage.
    E_spin = ½ I_3 n² und E_0 = E_ges - E_spin sind die Größen aus Gl. (43).
    E_kipp und E_roll teilen die Schwingungsenergie für kleine Winkel auf die beiden
    Schwingungen auf, so wie in Gl. (40), aber ohne den Spinanteil der Drehrate.
    """
    M, J, a = stein.masse, stein.J, stein.a
    r = kontaktpunkt(stein, u) - stein.schwerpunkt
    v = np.cross(r, w)
    n = np.sum(u * w, axis=1)
    E_rot = 0.5 * np.einsum("ni,ij,nj->n", w, J, w)
    E_trans = 0.5 * M * np.sum(v ** 2, axis=1)
    hoehe = -np.sum(u * r, axis=1)                    # Schwerpunkt über dem Boden
    E_pot = M * G * (hoehe - a)
    E_ges = E_rot + E_trans + E_pot
    E_spin = 0.5 * J[2, 2] * n ** 2
    w_schwingung = w - n[:, None] * u                 # Drehrate ohne den Spin
    E_kipp = (0.5 * (J[1, 1] + M * a ** 2) * w_schwingung[:, 1] ** 2
              + 0.5 * M * G * (stein.rho_x - a) * u[:, 0] ** 2)
    E_roll = (0.5 * (J[0, 0] + M * a ** 2) * w_schwingung[:, 0] ** 2
              + 0.5 * M * G * (stein.rho_y - a) * u[:, 1] ** 2)
    return {"E_rot": E_rot, "E_trans": E_trans, "E_pot": E_pot, "E_ges": E_ges,
            "E_spin": E_spin, "E_0": E_ges - E_spin, "E_kipp": E_kipp, "E_roll": E_roll}


def noetige_reibung(stein, u, w, w_punkt):
    """Verhältnis von Tangential- zu Normalkraft am Kontaktpunkt, das der Stein für
    Rollen ohne Gleiten braucht. Ist es größer als der Haftreibungskoeffizient, rutscht er.

    Kontaktkraft aus Gl. (1): f = M (dv/dt + g u), und dv/dt folgt aus v = r × w:
    dv/dt = r' × w + r × w' + w × (r × w)   (Ableitung im mitbewegten Körpersystem).
    """
    r = kontaktpunkt(stein, u) - stein.schwerpunkt
    r_punkt = kontaktpunkt_ableitung(stein, u, np.cross(u, w))
    a_s = np.cross(r_punkt, w) + np.cross(r, w_punkt) + np.cross(w, np.cross(r, w))
    f = stein.masse * (a_s + G * u)
    normal = np.sum(f * u, axis=1)
    tangential = np.linalg.norm(f - normal[:, None] * u, axis=1)
    return tangential / normal


# Lage und Position aus den Sensordaten

def ruhephasen(t, acc, w, fenster_s=0.3):
    """True, wo der Stein ruhig liegt: kaum Drehung und gleichbleibende Beschleunigung."""
    rate = (len(t) - 1) / (t[-1] - t[0])
    k = max(3, int(round(fenster_s * rate)))
    w_max = maximum_filter1d(np.linalg.norm(w, axis=1), k, mode="nearest")
    betrag = np.linalg.norm(acc, axis=1)
    mittel = uniform_filter1d(betrag, k, mode="nearest")
    streuung = np.sqrt(np.maximum(uniform_filter1d(betrag ** 2, k, mode="nearest") - mittel ** 2, 0))
    return (w_max < 0.05) & (streuung < 0.08)


def lage_berechnen(t, acc, w, ruhe, k_ruhe=1.0):
    """Lage des Steins (Drehung Körper -> Welt) zu jedem Messpunkt, als scipy-Rotation.

    Das Gyroskop wird aufintegriert. Der Beschleunigungssensor korrigiert die Lage nur,
    solange der Stein ruht: Beim Schaukeln beschleunigt der Schwerpunkt so stark, dass
    der Sensor die Senkrechte falsch anzeigen würde (beim Kippen um etwa das 2,5-Fache
    des wahren Winkels, sogar mit falschem Vorzeichen).
    Die Startlage ist das Weltsystem. Die Lage bei der Kalibrierung ist also der Bezug
    für alle Winkel und für die Position.
    """
    qw, qx, qy, qz = 1.0, 0.0, 0.0, 0.0
    quaternionen = np.empty((len(t), 4))
    quaternionen[0] = (qx, qy, qz, qw)               # scipy will die Reihenfolge x, y, z, w
    # Python-Zahlen statt numpy in der Schleife, das ist hier viel schneller
    t_l, acc_l, w_l, ruhe_l = t.tolist(), acc.tolist(), w.tolist(), ruhe.tolist()
    for k in range(1, len(t_l)):
        dt = t_l[k] - t_l[k - 1]
        wx = 0.5 * (w_l[k - 1][0] + w_l[k][0])       # mittlere Drehrate im Zeitschritt
        wy = 0.5 * (w_l[k - 1][1] + w_l[k][1])
        wz = 0.5 * (w_l[k - 1][2] + w_l[k][2])
        if ruhe_l[k]:
            # die Senkrechte, wie sie die bisherige Lage sieht, zur gemessenen hindrehen
            ux, uy, uz = 2 * (qx * qz - qw * qy), 2 * (qy * qz + qw * qx), 1 - 2 * (qx * qx + qy * qy)
            ax, ay, az = acc_l[k]
            betrag = math.sqrt(ax * ax + ay * ay + az * az)
            ax, ay, az = ax / betrag, ay / betrag, az / betrag
            wx += k_ruhe * (ay * uz - az * uy)
            wy += k_ruhe * (az * ux - ax * uz)
            wz += k_ruhe * (ax * uy - ay * ux)
        betrag = math.sqrt(wx * wx + wy * wy + wz * wz)
        if betrag > 1e-12:
            # um den Winkel |w| dt weiterdrehen: q = q * (cos, sin * Achse)
            halb = 0.5 * betrag * dt
            c, s = math.cos(halb), math.sin(halb) / betrag
            dx, dy, dz = wx * s, wy * s, wz * s
            qw, qx, qy, qz = (qw * c - qx * dx - qy * dy - qz * dz,
                              qw * dx + qx * c + qy * dz - qz * dy,
                              qw * dy - qx * dz + qy * c + qz * dx,
                              qw * dz + qx * dy - qy * dx + qz * c)
            norm = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
            qw, qx, qy, qz = qw / norm, qx / norm, qy / norm, qz / norm
        quaternionen[k] = (qx, qy, qz, qw)
    return Rotation.from_quat(quaternionen)


def lage_um_bezug(t, acc, w, ruhe, i_bezug):
    """Wie lage_berechnen, aber mit dem Bezug beim Messpunkt i_bezug (der Ruhephase der
    Kalibrierung): von dort vorwärts bis zum Ende und rückwärts bis zum Anfang. So zählt
    auch, was vor der Ruhephase passiert ist, z. B. wenn der Stein gleich angedreht wurde.
    Rückwärts heißt: Zeit umdrehen, und die Drehrate wechselt dabei das Vorzeichen."""
    vor = lage_berechnen(t[i_bezug:], acc[i_bezug:], w[i_bezug:], ruhe[i_bezug:]).as_quat()
    if i_bezug == 0:
        return Rotation.from_quat(vor)
    s = slice(i_bezug, None, -1)                     # von i_bezug rückwärts bis 0
    zurueck = lage_berechnen(-t[s], acc[s], -w[s], ruhe[s]).as_quat()
    return Rotation.from_quat(np.concatenate([zurueck[:0:-1], vor]))


def winkel(lage):
    """Kipp-, Roll- und Drehwinkel in rad und die Senkrechte u im Körpersystem.

    kipp  wie hoch die +x-Spitze über der Waagrechten steht (Kippen von Spitze zu Spitze)
    roll  wie hoch die +y-Seite über der Waagrechten steht (Rollen von Seite zu Seite)
    dreh  Richtung der langen Achse in der Waagrechten, von oben gesehen gegen den
          Uhrzeigersinn, fortlaufend über mehrere Umdrehungen, 0 bei der Kalibrierung
    """
    R = lage.as_matrix()
    u = R[:, 2, :]                                   # 3. Zeile = Welt-z im Körpersystem
    kipp = np.arcsin(np.clip(u[:, 0], -1, 1))
    roll = np.arcsin(np.clip(u[:, 1], -1, 1))
    dreh = np.unwrap(np.arctan2(R[:, 1, 0], R[:, 0, 0]))
    return kipp, roll, dreh, u


def position_berechnen(stein, t, lage, u, w):
    """Weg des Sensors im Weltsystem in m, 0 bei der Kalibrierung.

    Beim Rollen ohne Gleiten dreht sich der Stein in jedem Moment um den Kontaktpunkt p,
    der Sensor bei s bewegt sich also mit v = w × (s - p). Das wird aufintegriert.
    Solange der Stein rutscht oder von Hand bewegt wird, stimmt die Position nicht.
    """
    p = kontaktpunkt(stein, u)
    v = lage.apply(np.cross(w, stein.sensor - p))
    return cumulative_trapezoid(v, t, axis=0, initial=0)


# Bewegungsgleichungen nach Garcia & Hubbard

def lineare_moden(stein):
    """Kipp- und Rollschwingung bei kleinen Winkeln und ohne Spin.

    Für kleine Drehwinkel q = (um x, um y) gilt Mq'' + Kq = 0. Massenmatrix ist der
    Trägheitstensor um den Kontaktpunkt (J + M a² im xy-Block), Steifigkeit
    M g (ρ - a) zur jeweiligen Krümmung. J_xy (Kielwinkel) koppelt beide ein wenig.
    Rückgabe: Frequenzen in Hz und Schwingungsformen als Spalten, Reihenfolge [Kippen, Rollen].
    """
    M, a = stein.masse, stein.a
    massen = stein.J[:2, :2] + M * a ** 2 * np.eye(2)
    steifigkeit = M * G * np.diag([stein.rho_y - a, stein.rho_x - a])
    omega2, formen = eigh(steifigkeit, massen)
    reihenfolge = np.argsort(np.abs(formen[0]))      # Kippen dreht fast nur um y
    return np.sqrt(omega2[reihenfolge]) / (2 * np.pi), formen[:, reihenfolge]


def bewegungsgleichung(t, zustand, stein):
    """Rechte Seite der Bewegungsgleichungen, Rollen ohne Gleiten und ohne Verluste.

    Zustand: Drehrate w und Senkrechte u, beide im Körpersystem.
        u' = u × w                                               (Gl. 3)
        I' w' = M r × (r' × w + (w × r) × w + g u) - w × (J w)   (Gl. 8a)
    r zeigt vom Schwerpunkt zum Kontaktpunkt, I' = J + M (|r|² E - r rᵀ) ist der
    Trägheitstensor um den Kontaktpunkt.
    """
    w = zustand[:3]
    u = zustand[3:] / np.linalg.norm(zustand[3:])
    M, J = stein.masse, stein.J
    r = kontaktpunkt(stein, u) - stein.schwerpunkt
    u_punkt = np.cross(u, w)
    r_punkt = kontaktpunkt_ableitung(stein, u, u_punkt)
    I_strich = J + M * (r @ r * np.eye(3) - np.outer(r, r))
    rechts = M * np.cross(r, np.cross(r_punkt, w) + np.cross(np.cross(w, r), w) + G * u) - np.cross(w, J @ w)
    return np.concatenate([np.linalg.solve(I_strich, rechts), u_punkt])


def simuliere(stein, w0, u0, t):
    """Löst die Bewegungsgleichungen ab dem Zustand (w0, u0) für die Zeiten t.
    Gibt die erreichten Zeiten, w und u zurück."""
    loesung = solve_ivp(bewegungsgleichung, (t[0], t[-1]), np.concatenate([w0, u0]), t_eval=t,
                        args=(stein,), method="DOP853", rtol=1e-9, atol=1e-11)
    u = loesung.y[3:].T
    return loesung.t, loesung.y[:3].T, u / np.linalg.norm(u, axis=1, keepdims=True)


def drehmomentkonstanten(stein, amplitude_grad=0.3, perioden=10):
    """K für Kipp- und Rollschwingung (Gl. 41: mittleres Drehmoment um die Senkrechte
    = K mal Schwingungsenergie), dimensionslos. Rückgabe (K_kipp, K_roll).

    Statt der langen Formel (42) wird K direkt aus den Bewegungsgleichungen bestimmt:
    Der Stein startet ohne Spin mit einer kleinen reinen Kipp- bzw. Rollschwingung.
    Dann wächst der Spin im Mittel gleichmäßig mit dn/dt = K E_0 / I_3 (Gl. 41, 44).
    """
    frequenzen, formen = lineare_moden(stein)
    K = []
    for f, form in zip(frequenzen, formen.T):
        q = np.radians(amplitude_grad) * form / np.abs(form).max()
        u0 = Rotation.from_rotvec([q[0], q[1], 0.0]).inv().apply([0.0, 0.0, 1.0])
        t = np.linspace(0, perioden / f, 40 * perioden)
        t, w, u = simuliere(stein, np.zeros(3), u0, t)
        n = np.sum(u * w, axis=1)
        E_0 = energien(stein, u0[None, :], np.zeros((1, 3)))["E_ges"][0]
        K.append(stein.J[2, 2] * np.polyfit(t, n, 1)[0] / E_0)
    return K[0], K[1]


def spinmodell(t, n0, K, t_r):
    """Spin nach Gl. (45), umgeschrieben mit dem Umkehrzeitpunkt t_r (dort ist n = 0):
    n(t) = n0 tanh(K n0 (t - t_r) / 2). n0 gehört zur gesamten Energie (½ I_3 n0² = E)
    und hat das Vorzeichen des Spins nach der Umkehr."""
    return n0 * np.tanh(0.5 * K * n0 * (t - t_r))


def umkehrzeit_gh(K, n0, p):
    """Zeit vom Loslassen bis zur Umkehr nach Gl. (46'). p ist der Anteil der
    Anfangsenergie im Spin, 1 - p der Anteil in der Schwingung."""
    return np.log((1 + np.sqrt(p)) ** 2 / (1 - p)) / (K * n0)


def max_schwingungsenergie(stein, mu):
    """Größte Schwingungsenergie, bei der der Stein noch ohne Rutschen schwingt, Gl. (22)."""
    gh = stein.parameter_gh()
    return 0.5 * mu ** 2 * gh["alpha"] ** 2 * gh["phi"] / (1 - gh["phi"]) * stein.masse * G * stein.a
