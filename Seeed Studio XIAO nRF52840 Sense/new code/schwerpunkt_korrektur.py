"""Schwerpunkt-Korrektur der Beschleunigung (Hebelarm-Korrektur), Stand 10.12.2026.

Wird von auswerten_v3.py benutzt, wenn dort SCHWERPUNKT_KORREKTUR = True steht. Mit False
rechnet auswerten_v3.py genau wie auswerten_v2.py, und diese Datei wird nicht gebraucht.

Warum
-----
Der Beschleunigungssensor (LSM6DS3TR-C auf dem XIAO-Board) sitzt nicht im Schwerpunkt S des
Steins, sondern um den Hebelarm r daneben. Der Stein ist ein starrer Körper, also gilt für den
Ort P = S + r des Sensors (alle Vektoren im Körpersystem des Steins):

    a_P = a_S + α × r + ω × (ω × r)

    α × r          Tangentialanteil (Euler): kommt von der Winkelbeschleunigung α = dω/dt.
                   Groß beim Schaukeln (Kippen um 6,8 Hz, Rollen um 2,2 Hz).
    ω × (ω × r)    Zentripetalanteil: zeigt vom Sensor zur Drehachse. Beim Spin um die
                   Hochachse ist er ω_z² mal dem waagrechten Abstand des Sensors von der Achse.

Der Sensor misst nicht a, sondern f = a − g (die "spezifische Kraft", in Ruhe 9,81 m/s² nach
oben). g ist an beiden Punkten gleich, deshalb gilt dieselbe Gleichung auch für die Messwerte:

    f_S = f_P − α × r − ω × (ω × r)                                              (K1)

Das Gyroskop braucht keine Korrektur: Auf einem starren Körper ist ω überall gleich.
Nützlich ist f_S, weil M f_S genau die Kraft ist, die der Tisch auf den Stein ausübt
(M a_S = M g + F). Aus f_S folgt also direkt, wie viel Haftreibung der Stein gerade braucht.

Was die Korrektur in der Auswertung ändert
------------------------------------------
Winkel, Spin, Energien, Umkehrzeit, K und Simulation kommen nur aus dem Gyroskop
(stein.lage_berechnen). Die Beschleunigung geht dort nur in Ruhe ein, und in Ruhe sind ω und α
null, die Korrektur also auch. Diese Ergebnisse bleiben deshalb gleich. Anders wird alles, was
die Beschleunigung während der Bewegung zeigt: Bild 1 (b), die größte Beschleunigung und das
neue Bild 9 (Vergleich mit der Rollbedingung und gemessene Haftreibung).

Den Hebelarm r aus den Messdaten schätzen
-----------------------------------------
Rollt der Stein ohne zu gleiten, folgt die Beschleunigung des Schwerpunkts aus der
Rollbedingung v_S = r_K × ω (Gl. 6, r_K vom Schwerpunkt zum Auflagepunkt), abgeleitet wie in
stein.noetige_reibung:

    a_S = r_K' × ω + r_K × α + ω × (r_K × ω),   f_S = a_S + g u                  (K2)

Setzt man (K2) in (K1) ein, bleibt f_P − f_S(Rollbedingung) = (α × ·  +  ω × (ω × ·)) r, und das
ist linear in r. Über alle Messpunkte, in denen der Stein frei rollt, gibt das ein lineares
Gleichungssystem, das mit kleinsten Quadraten gelöst wird (hebelarm_schaetzen). Die Schätzung
setzt Rollen ohne Gleiten und die Form der Unterseite aus stein.py voraus. In z bestimmt sie
eigentlich die Höhe des Sensors über dem Auflagepunkt, a + r_z: Ein Fehler in der
Schwerpunkthöhe a des Modells landet also in r_z.

Einheiten: SI (m, s, rad), so wie in stein.py. Die Einstellungen in auswerten_v3.py sind in mm.
"""
import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import savgol_filter

import stein

# Breite des Savitzky-Golay-Fensters (Polynom 3. Grades) für ω, α = dω/dt und die geglättete
# Beschleunigung. 0,08 s lässt alles bis etwa 15 Hz fast unverändert durch, also Kippen (6,8 Hz)
# und Rollen (2,2 Hz), dämpft aber das Rauschen, das beim Ableiten des Gyroskops stark wächst.
GLAETTUNG_S = 0.08


def hebelarm_aus_modell(modell):
    """Hebelarm laut stein.py: angenommener Ort des Sensors (SENSOR_MM, Mitte der Tasche
    "Sensor+Akku") minus Schwerpunkt aus Fusion. Nur eine Annahme, nicht gemessen."""
    return np.asarray(modell.sensor, float) - np.asarray(modell.schwerpunkt, float)


def ableitungen(w, rate, glaettung_s=GLAETTUNG_S):
    """Geglättete Drehrate ω und Winkelbeschleunigung α = dω/dt, beide (N, 3) im Körpersystem.
    Savitzky-Golay statt einfacher Differenzen: ohne Zeitverschiebung und mit wenig Rauschen."""
    fenster = max(5, int(round(glaettung_s * rate)) | 1)
    w_glatt = savgol_filter(w, fenster, 3, axis=0)
    alpha = savgol_filter(w, fenster, 3, deriv=1, delta=1 / rate, axis=0)
    return w_glatt, alpha


def glaetten(x, rate, glaettung_s=GLAETTUNG_S):
    """Dieselbe Glättung wie für ω, für Beschleunigungen (damit alles gleich gefiltert ist)."""
    fenster = max(5, int(round(glaettung_s * rate)) | 1)
    return savgol_filter(x, fenster, 3, axis=0)


def _kreuzmatrix(v):
    """[v]× mit [v]× r = v × r, für jedes der N Zeitpunkte: Form (N, 3, 3)."""
    x, y, z = np.moveaxis(v, -1, 0)
    null = np.zeros_like(x)
    return np.stack([np.stack([null, -z, y], -1),
                     np.stack([z, null, -x], -1),
                     np.stack([-y, x, null], -1)], -2)


def hebelarm_matrix(w, alpha):
    """Matrix H mit H r = α × r + ω × (ω × r), Form (N, 3, 3). Damit ist (K1) f_S = f_P − H r."""
    W = _kreuzmatrix(w)
    return _kreuzmatrix(alpha) + W @ W


def korrigieren(acc, w, rate, hebelarm, glaettung_s=GLAETTUNG_S):
    """Beschleunigung am Sensor -> Beschleunigung im Schwerpunkt, Gl. (K1).

    acc       gemessene Beschleunigung am Sensor (N, 3) in m/s², im Körpersystem
    w         Drehrate (N, 3) in rad/s, im Körpersystem
    hebelarm  r = Ort des Sensors minus Schwerpunkt (3,) in m, im Körpersystem

    Rückgabe: dict mit
      acc_S        f_S, korrigierte Beschleunigung (das Rauschen des Sensors bleibt erhalten)
      tangential   α × r          (N, 3)
      zentripetal  ω × (ω × r)    (N, 3)
      w_glatt, alpha
    """
    r = np.asarray(hebelarm, float)
    w_glatt, alpha = ableitungen(w, rate, glaettung_s)
    tangential = np.cross(alpha, r)
    zentripetal = np.cross(w_glatt, np.cross(w_glatt, r))
    return {"acc_S": acc - tangential - zentripetal, "tangential": tangential,
            "zentripetal": zentripetal, "w_glatt": w_glatt, "alpha": alpha, "hebelarm": r}


def aus_rollbedingung(modell, u, w, alpha, g=stein.G):
    """Was ein Sensor im Schwerpunkt messen müsste, wenn der Stein ohne Gleiten rollt, Gl. (K2).
    u ist die Senkrechte im Körpersystem (aus den Winkeln), w und alpha geglättet."""
    r_K = stein.kontaktpunkt(modell, u) - modell.schwerpunkt
    r_K_punkt = stein.kontaktpunkt_ableitung(modell, u, np.cross(u, w))
    a_S = np.cross(r_K_punkt, w) + np.cross(r_K, alpha) + np.cross(w, np.cross(r_K, w))
    return a_S + g * u


def kraftverhaeltnis(f, u):
    """Tangential- durch Normalkraft am Auflagepunkt aus der spezifischen Kraft im Schwerpunkt
    (Kontaktkraft = M f). Wo die Normalkraft fast null ist (Stein hebt ab), steht NaN."""
    normal = np.sum(f * u, axis=1)
    tangential = np.linalg.norm(f - normal[:, None] * u, axis=1)
    mit_kontakt = normal > 0.2 * stein.G
    return np.where(mit_kontakt, tangential / np.where(mit_kontakt, normal, 1.0), np.nan)


def hebelarm_schaetzen(modell, acc, w, u, rate, auswahl, g=stein.G, glaettung_s=GLAETTUNG_S, bloecke=10):
    """Schätzt den Hebelarm r aus den Messdaten mit kleinsten Quadraten (siehe oben).

    auswahl  bool-Feld (N,): nur Messpunkte, in denen der Stein frei auf dem Tisch rollt
             (nach dem Loslassen, solange er sich bewegt, ohne Hand)
    g        Betrag der Beschleunigung in Ruhe (aus der Kalibrierung), damit in Ruhe genau
             die Schwerkraft abgezogen wird

    Unsicherheit: Benachbarte Messpunkte sind nicht unabhängig (Glättung, Modellfehler, die über
    viele Schwingungen gleich bleiben), der formale Fehler der kleinsten Quadrate wäre viel zu
    klein. Deshalb Jackknife über Zeitblöcke: Die Auswahl wird in 'bloecke' gleich lange Stücke
    geteilt, r wird jeweils ohne eines davon geschätzt, und die Streuung dieser Schätzungen gibt
    den Fehler.

    Rückgabe: dict mit hebelarm (m), fehler (m, 1σ), punkte (Zahl der Messpunkte),
    oder None, wenn zu wenig Bewegung da ist.
    """
    if auswahl.sum() < rate:   # weniger als 1 s Bewegung reicht nicht
        return None
    w_glatt, alpha = ableitungen(w, rate, glaettung_s)
    f_P = glaetten(acc, rate, glaettung_s)
    f_roll = aus_rollbedingung(modell, u, w_glatt, alpha, g)
    H = hebelarm_matrix(w_glatt, alpha)[auswahl]
    y = (f_P - f_roll)[auswahl]
    # Normalgleichungen H^T H r = H^T y, für jeden Block einzeln aufsummiert
    stuecke = np.array_split(np.arange(len(H)), bloecke)
    N_teil = np.array([np.einsum("nij,nik->jk", H[i], H[i]) for i in stuecke])
    b_teil = np.array([np.einsum("nij,ni->j", H[i], y[i]) for i in stuecke])
    N, b = N_teil.sum(axis=0), b_teil.sum(axis=0)
    if np.linalg.cond(N) > 1e8:   # zu wenig Drehung in einer Richtung, r nicht bestimmbar
        return None
    r = np.linalg.solve(N, b)
    ohne_einen = np.array([np.linalg.solve(N - Ni, b - bi) for Ni, bi in zip(N_teil, b_teil)])
    fehler = np.sqrt((bloecke - 1) / bloecke * np.sum((ohne_einen - ohne_einen.mean(axis=0)) ** 2, axis=0))
    return {"hebelarm": r, "fehler": fehler, "punkte": int(auswahl.sum())}


def abweichung_rollbedingung(modell, acc, w, u, rate, auswahl, hebelarm, g=stein.G, glaettung_s=GLAETTUNG_S):
    """Wie gut die Beschleunigung zur Rollbedingung passt: Effektivwert von |f − f_Roll| in m/s²
    über die ausgewählten Messpunkte, einmal am Sensor (ohne Korrektur) und einmal im
    Schwerpunkt mit dem Hebelarm 'hebelarm'. Wird es mit Korrektur kleiner, passt r."""
    w_glatt, alpha = ableitungen(w, rate, glaettung_s)
    f_P = glaetten(acc, rate, glaettung_s)
    f_roll = aus_rollbedingung(modell, u, w_glatt, alpha, g)
    korrektur = hebelarm_matrix(w_glatt, alpha) @ np.asarray(hebelarm, float)

    def effektiv(x):
        return float(np.sqrt(np.mean(np.sum(x[auswahl] ** 2, axis=1)))) if auswahl.any() else np.nan

    return {"ohne": effektiv(f_P - f_roll), "mit": effektiv(f_P - korrektur - f_roll),
            "f_P": f_P, "f_S": f_P - korrektur, "f_roll": f_roll}


def effektivwert(x, rate, breite_s=0.25):
    """Gleitender Effektivwert des Betrags eines (N, 3)-Feldes über 'breite_s' Sekunden,
    um zu zeigen, wie groß ein schwingender Anteil im Mittel ist."""
    k = max(3, int(round(breite_s * rate)))
    return np.sqrt(uniform_filter1d(np.sum(x ** 2, axis=1), k, mode="nearest"))
