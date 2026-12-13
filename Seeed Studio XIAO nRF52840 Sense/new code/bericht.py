"""Die PDF-Berichte der Auswertung.

auswerten_v2.py rechnet und zeichnet, bericht.py schreibt. Pro Messung entsteht
auswertung_v2/<messung>/0_bericht.pdf: zuerst eine Seite mit dem Ergebnis und allen Prüfungen,
dann zu jedem Bild, was es zeigt, was man physikalisch erwartet, was es bedeutet, wenn die
Messung davon abweicht, und was in dieser Messung herauskommt. Am Ende steht, warum Messung
und Modell nicht übereinstimmen. Über alle Messungen entsteht auswertung_v2/gesamtbericht.pdf.

Gesetzt wird nur mit matplotlib, es braucht also kein weiteres Paket und kein LaTeX.
Die Bilder werden direkt in die Seite gezeichnet (Vektorgrafik, gleiche Funktion wie für
die einzelnen PNG/PDF-Dateien).

Die Gleichungsnummern beziehen sich auf Garcia & Hubbard, Proc. R. Soc. Lond. A 418,
165-197 (1988), wie in auswerten_v2.py und stein.py.
"""
from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.font_manager import FontProperties
from matplotlib.gridspec import GridSpec
from matplotlib.layout_engine import ConstrainedLayoutEngine
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.textpath import TextToPath

SEITE = (8.27, 11.69)                                   # A4 in Zoll
RAND = {"links": 0.65, "rechts": 0.65, "oben": 0.6, "unten": 0.75}
BREITE = SEITE[0] - RAND["links"] - RAND["rechts"]      # so breit sind auch alle Bilder
SCHRIFT = 9.2                                           # Grundschrift in pt
ZEILE = 1.36                                            # Zeilenabstand, Vielfaches der Schrift

FARBE = {"ok": "#1baf7a", "warnung": "#eda100", "fehler": "#e34948", "info": "#2a78d6",
         "text": "#0b0b0b", "grau": "#52514e", "hell": "#a9a8a3", "linie": "#d6d5d0",
         "flaeche": "#f3f2ee"}
STATUS = {"ok": "passt", "warnung": "auffällig", "fehler": "stark abweichend / gestört", "info": "Hinweis"}
RANG = {"fehler": 0, "warnung": 1, "info": 2, "ok": 3}


# Zahlen

def gueltig(*werte):
    """True, wenn alle Werte echte endliche Zahlen sind."""
    for wert in werte:
        try:
            if wert is None or not np.isfinite(float(wert)):
                return False
        except (TypeError, ValueError):
            return False
    return True


def zahl(wert, format=".2f", einheit=""):
    """Zahl mit Dezimalkomma und echtem Minuszeichen, '–' wenn es sie nicht gibt."""
    if not gueltig(wert):
        return "–"
    text = f"{float(wert):{format}}".replace(".", ",").replace("-", "−")
    if einheit == "°":   # Winkel ohne Leerzeichen
        return text + einheit
    return text + (" " + einheit if einheit else "")


def prozent(wert, format=".0f"):
    return zahl(100 * wert, format, "%") if gueltig(wert) else "–"


# Setzen

_MESSER = TextToPath()
_BREITEN = {}


def _breite(text, groesse, fett=False):
    """Breite eines Textes in Zoll (mit Formeln in $...$)."""
    schluessel = (text, groesse, fett)
    if schluessel not in _BREITEN:
        schrift = FontProperties(size=groesse, weight="bold" if fett else "normal")
        try:
            breite = _MESSER.get_text_width_height_descent(text, schrift, ismath=text.count("$") >= 2)[0]
        except Exception:   # z. B. eine Formel, die mathtext nicht kennt: grob schätzen
            breite = 0.55 * groesse * len(text)
        _BREITEN[schluessel] = breite / 72
    return _BREITEN[schluessel]


def umbrechen(text, breite, groesse, fett=False, erste=None):
    """Zerlegt den Text in Zeilen, die höchstens 'breite' Zoll breit sind (die erste
    höchstens 'erste'). Formeln in $...$ und Wörter mit geschütztem Leerzeichen bleiben ganz."""
    woerter = []
    for wort in text.split(" "):
        if woerter and woerter[-1].count("$") % 2 == 1:   # noch in einer Formel
            woerter[-1] += " " + wort
        elif wort:
            woerter.append(wort)
    zeilen, zeile = [], ""
    for wort in woerter:
        probe = f"{zeile} {wort}" if zeile else wort
        grenze = erste if (erste is not None and not zeilen) else breite
        if zeile and _breite(probe, groesse, fett) > grenze:
            zeilen.append(zeile)
            zeile = wort
        else:
            zeile = probe
    if zeile:
        zeilen.append(zeile)
    return zeilen or [""]


class Bericht:
    """Ein PDF aus A4-Seiten, die von oben nach unten gefüllt werden."""

    def __init__(self, pfad, titel, fuss):
        self.pfad = pfad
        self.pdf = PdfPages(pfad, metadata={"Title": titel, "Creator": "auswerten_v2.py (Wackelstein)"})
        self.fuss = fuss
        self.fig = None
        self.seite = 0
        self.y = 0.0
        self.hat_bild = False

    # Seiten

    def neue_seite(self):
        self._abschliessen()
        self.fig = plt.figure(figsize=SEITE)
        self.seite += 1
        self.y = SEITE[1] - RAND["oben"]
        self.hat_bild = False

    def _abschliessen(self):
        if self.fig is None:
            return
        unten = 0.45 / SEITE[1]
        self.fig.text(RAND["links"] / SEITE[0], unten, self.fuss, fontsize=7.5, color=FARBE["hell"])
        self.fig.text(1 - RAND["rechts"] / SEITE[0], unten, f"Seite {self.seite}", fontsize=7.5,
                      color=FARBE["hell"], ha="right")
        self.pdf.savefig(self.fig)
        plt.close(self.fig)
        self.fig = None

    def schliessen(self):
        self._abschliessen()
        self.pdf.close()

    def _platz(self, hoehe):
        """Neue Seite, wenn nicht mehr 'hoehe' Zoll Platz ist."""
        if self.fig is None or self.y - hoehe < RAND["unten"]:
            self.neue_seite()

    def _text(self, x, y, text, **optionen):
        """Text mit der Oberkante bei y, x und y in Zoll von links unten."""
        optionen.setdefault("color", FARBE["text"])
        self.fig.text(x / SEITE[0], y / SEITE[1], text, va="top", ha="left", **optionen)

    def _linie(self, x0, x1, y, farbe=None, breite=0.6):
        self.fig.add_artist(Line2D([x0 / SEITE[0], x1 / SEITE[0]], [y / SEITE[1]] * 2, lw=breite,
                                   color=farbe or FARBE["linie"], transform=self.fig.transFigure))

    def abstand(self, hoehe):
        if self.fig is not None:
            self.y -= hoehe

    # Bausteine

    def titel(self, text, unterzeile=""):
        self.neue_seite()
        for zeile in umbrechen(text, BREITE, 17, True):
            self._text(RAND["links"], self.y, zeile, fontsize=17, fontweight="bold")
            self.y -= 17 * 1.3 / 72
        if unterzeile:
            self.y -= 0.03
            for zeile in umbrechen(unterzeile, BREITE, 9.5):
                self._text(RAND["links"], self.y, zeile, fontsize=9.5, color=FARBE["grau"])
                self.y -= 9.5 * ZEILE / 72
        self.y -= 0.08
        self._linie(RAND["links"], SEITE[0] - RAND["rechts"], self.y, FARBE["text"], 0.8)
        self.y -= 0.12

    def ueberschrift(self, text, ebene=1):
        groesse = {1: 13.5, 2: 10.5}[ebene]
        hoehe = groesse * 1.3 / 72
        # nicht allein unten auf der Seite stehen lassen
        self._platz(0.2 + hoehe + 3 * SCHRIFT * ZEILE / 72)
        if self.y < SEITE[1] - RAND["oben"] - 0.05:
            self.y -= 0.22 if ebene == 1 else 0.12
        for zeile in umbrechen(text, BREITE, groesse, True):
            self._text(RAND["links"], self.y, zeile, fontsize=groesse, fontweight="bold")
            self.y -= hoehe
        if ebene == 1:
            self.y -= 0.03
            self._linie(RAND["links"], SEITE[0] - RAND["rechts"], self.y + 0.01)
            self.y -= 0.06
        else:
            self.y -= 0.03

    def absatz(self, text, groesse=SCHRIFT, farbe=None, fett=False, einzug=0.0, marke=None,
               markenfarbe=None, fuehrung=None, nach=0.06):
        """Ein Absatz. 'marke' steht links vor der ersten Zeile (Aufzählung, Ampelpunkt),
        'fuehrung' fett am Anfang der ersten Zeile."""
        x = RAND["links"] + einzug
        breite = BREITE - einzug
        hoehe = groesse * ZEILE / 72
        erste = None
        if fuehrung:
            vorne = _breite(fuehrung + " ", groesse, True)
            erste = breite - vorne
        zeilen = umbrechen(text, breite, groesse, fett, erste) if text else []
        if fuehrung and not zeilen:
            zeilen = [""]
        for i, zeile in enumerate(zeilen):
            self._platz(hoehe)
            if i == 0 and marke:
                self._text(x - 0.17, self.y + 0.005, marke, fontsize=groesse, color=markenfarbe or farbe)
            if i == 0 and fuehrung:
                self._text(x, self.y, fuehrung, fontsize=groesse, fontweight="bold", color=farbe)
                self._text(x + vorne, self.y, zeile, fontsize=groesse, color=farbe,
                           fontweight="bold" if fett else "normal")
            else:
                self._text(x, self.y, zeile, fontsize=groesse, color=farbe,
                           fontweight="bold" if fett else "normal")
            self.y -= hoehe
        self.y -= nach

    def punkt(self, text, **optionen):
        self.absatz(text, einzug=0.2, marke="•", nach=0.03, **optionen)

    def ampel(self, status, titel, text):
        self.absatz(text, einzug=0.2, marke="●", markenfarbe=FARBE[status], fuehrung=titel + ":", nach=0.045)

    def kasten(self, zeilen, groesse=SCHRIFT):
        """Grau hinterlegter Kasten mit (fett, normal)-Zeilenpaaren, für die wichtigsten Zahlen."""
        hoehe = groesse * ZEILE / 72
        links = max((_breite(f + "  ", groesse, True) for f, _ in zeilen), default=0)
        links = min(links, 0.45 * BREITE)
        gesetzt = [(f, umbrechen(t, BREITE - links - 0.25, groesse)) for f, t in zeilen]
        gesamt = sum(len(z) for _, z in gesetzt) * hoehe + 0.16
        self._platz(gesamt)
        self.fig.add_artist(Rectangle((RAND["links"] / SEITE[0], (self.y - gesamt) / SEITE[1]),
                                      BREITE / SEITE[0], gesamt / SEITE[1], transform=self.fig.transFigure,
                                      color=FARBE["flaeche"], lw=0, zorder=-1))
        self.y -= 0.08
        for fett, teile in gesetzt:
            self._text(RAND["links"] + 0.12, self.y, fett, fontsize=groesse, fontweight="bold")
            for zeile in teile:
                self._text(RAND["links"] + 0.12 + links, self.y, zeile, fontsize=groesse)
                self.y -= hoehe
        self.y -= 0.14

    def tabelle(self, kopf, zeilen, breiten, groesse=7.8, rechts=()):
        """Tabelle; 'breiten' als Anteile der Seitenbreite, 'rechts' = rechtsbündige Spalten.
        Eine Zelle ist Text oder (Text, Farbe). Lange Zellen werden in der Spalte umgebrochen."""
        spalten = np.array(breiten, float) / np.sum(breiten) * BREITE
        xs = RAND["links"] + np.concatenate([[0], np.cumsum(spalten)[:-1]])
        hoehe = groesse * 1.3 / 72

        def zeile_setzen(zellen, fett=False):
            gesetzt = []
            for zelle, breite in zip(zellen, spalten):
                text, farbe = zelle if isinstance(zelle, tuple) else (zelle, None)
                gesetzt.append((umbrechen(str(text), breite - 0.08, groesse, fett), farbe))
            hoch = max(len(z) for z, _ in gesetzt) * hoehe + 0.05
            return gesetzt, hoch

        def zeichnen(gesetzt, hoch, fett=False):
            for i, ((teile, farbe), x, breite) in enumerate(zip(gesetzt, xs, spalten)):
                for j, teil in enumerate(teile):
                    rechtsbuendig = i in rechts
                    self.fig.text((x + (breite - 0.06 if rechtsbuendig else 0.02)) / SEITE[0],
                                  (self.y - j * hoehe) / SEITE[1], teil, fontsize=groesse, va="top",
                                  ha="right" if rechtsbuendig else "left", color=farbe or FARBE["text"],
                                  fontweight="bold" if fett else "normal")
            self.y -= hoch
            self._linie(RAND["links"], SEITE[0] - RAND["rechts"], self.y + 0.025, breite=0.4)

        kopf_gesetzt, kopf_hoch = zeile_setzen(kopf, True)
        self._platz(kopf_hoch + 2 * hoehe)
        zeichnen(kopf_gesetzt, kopf_hoch, True)
        for zellen in zeilen:
            gesetzt, hoch = zeile_setzen(zellen)
            if self.y - hoch < RAND["unten"]:
                self.neue_seite()
                zeichnen(kopf_gesetzt, kopf_hoch, True)
            zeichnen(gesetzt, hoch)
        self.y -= 0.1

    def bild(self, zeichner, hoehe):
        """Zeichnet ein Bild der Höhe 'hoehe' (Zoll) über die ganze Breite. 'zeichner' bekommt
        eine matplotlib-SubFigure und zeichnet hinein, genau wie in eine eigene Figure."""
        if self.fig is None or self.hat_bild or self.y - hoehe < RAND["unten"]:
            self.neue_seite()
        oben = SEITE[1] - RAND["oben"] - self.y
        unten = self.y - hoehe - RAND["unten"]
        hoch = SEITE[1] - RAND["oben"] - RAND["unten"]
        self.fig.set_layout_engine(ConstrainedLayoutEngine(
            rect=(RAND["links"] / SEITE[0], RAND["unten"] / SEITE[1], BREITE / SEITE[0], hoch / SEITE[1]),
            h_pad=0, w_pad=0, hspace=0, wspace=0))
        raster = GridSpec(3, 1, figure=self.fig, height_ratios=[max(oben, 1e-3), hoehe, max(unten, 1e-3)])
        zeichner(self.fig.add_subfigure(raster[1]))
        self.y -= hoehe + 0.12
        self.hat_bild = True

    def bloecke(self, liste):
        """Setzt eine Liste von Bausteinen, wie sie die Textfunktionen unten liefern."""
        for block in liste:
            art = block[0]
            if art == "h1":
                self.ueberschrift(block[1], 1)
            elif art == "h2":
                self.ueberschrift(block[1], 2)
            elif art == "p":
                self.absatz(block[1])
            elif art == "b":
                self.punkt(block[1])
            elif art == "a":
                self.ampel(block[1], block[2], block[3])
            elif art == "klein":
                self.absatz(block[1], groesse=8.2, farbe=FARBE["grau"])


# Prüfungen

def _a(status, titel, text, bild=None):
    return {"status": status, "titel": titel, "text": text, "bild": bild}


def richtung_text(k):
    """'n > 0' oder 'n < 0': die Drehrichtung, die die Kippschwingung schnell umkehrt."""
    return "n > 0" if k["K_kipp0"] < 0 else "n < 0"


def pruefungen(k):
    """Alle automatischen Prüfungen einer Messung als Liste von dicts (status, titel, text, bild).
    status: ok (passt), warnung (auffällig), fehler (stark abweichend oder gestört), info."""
    p = []
    art = k["art"]

    # Messtechnik (Bild 1)
    anteil_w, anteil_a = k["w_max"] / k["w_grenze"], k["a_max"] / k["a_grenze"]
    status = "fehler" if max(anteil_w, anteil_a) >= 0.98 else "warnung" if max(anteil_w, anteil_a) >= 0.85 else "ok"
    p.append(_a(status, "Messbereich",
                f"größte Drehrate {zahl(k['w_max'], '.1f', 'rad/s')} von {zahl(k['w_grenze'], '.1f', 'rad/s')}, "
                f"größte Beschleunigung {zahl(k['a_max'], '.0f', 'm/s²')} von {zahl(k['a_grenze'], '.0f', 'm/s²')}"
                + (". Der Sensor war übersteuert, Spitzen sind abgeschnitten." if status == "fehler" else "."), 1))
    verloren = k["verloren"] or 0
    if verloren == 0 and k["luecken"] == 0:
        p.append(_a("ok", "Funk", "keine Messwerte verloren.", 1))
    else:
        anteil = verloren / max(k["messwerte"] or 1, 1)
        status = "fehler" if anteil > 0.05 else "warnung" if anteil > 0.01 else "ok"
        p.append(_a(status, "Funk", f"{verloren} Messwerte verloren ({prozent(anteil, '.1f')}), "
                                    f"{k['luecken']} Lücken linear überbrückt.", 1))
    probleme = []
    if k["kal_ruhig"] == "nein":
        probleme.append("die Ruhephase war laut messen.py nicht ganz ruhig")
    if gueltig(k["gyro_rausch"]) and k["gyro_rausch"] > 0.02:
        probleme.append(f"das Gyroskop streut in der Ruhephase um {zahl(k['gyro_rausch'], '.3f', 'rad/s')}")
    if gueltig(k["g_kal"]) and abs(k["g_kal"] - 9.81) > 0.3:
        probleme.append(f"der Betrag der Beschleunigung in Ruhe ist {zahl(k['g_kal'], '.2f', 'm/s²')} statt 9,81")
    p.append(_a("warnung" if probleme else "ok", "Kalibrierung",
                ("; ".join(probleme) + ".") if probleme else
                f"Ruhephase ruhig (Gyro-Streuung {zahl(k['gyro_rausch'], '.4f', 'rad/s')}, "
                f"Beschleunigung {zahl(k['g_kal'], '.2f', 'm/s²')}).", 1))
    if gueltig(k["akku_v"]) and k["akku_v"] < 3.6:
        p.append(_a("warnung", "Akku", f"nur {zahl(k['akku_v'], '.2f', 'V')}. Unter etwa 3,7 V bricht die "
                                       "Spannung beim Senden ein, die Verbindung kann abreißen.", 1))
    if gueltig(k["einbau_grad"]) and abs(k["einbau_grad"]) > 5:
        p.append(_a("info", "Einbaukorrektur",
                    f"{zahl(k['einbau_grad'], '.1f', '°')}: so schräg war die Senkrechte in Ruhe gegen die z-Achse "
                    "des Boards. Sitzt das Board schief in der Tasche, ist das harmlos. Liegt der Stein selbst "
                    "schräg, liegt sein Schwerpunkt seitlich neben der Mitte, anders als im Modell.", 1))
    if k["hochgehoben"] is not None:
        p.append(_a("info", "Hochgehoben", f"bei {zahl(k['hochgehoben'], '.1f', 's')}, ausgewertet ist nur die "
                                           "Zeit davor.", 1))

    if art == "keine Bewegung":
        p.append(_a("fehler", "Bewegung", "Der Stein hat sich in dieser Messung nicht bewegt. Ausgewertet ist nichts.", 2))
        return p
    if art == "kein Spin":
        p.append(_a("warnung", "Spin", "Der Stein hat sich bewegt, aber der gemittelte Spin blieb unter "
                                       "0,1 rad/s. Umkehrzeit und Spinmodell gibt es nicht.", 2))

    # Eingriff von außen (Bild 3 und 4)
    if gueltig(k["eingriff"]):
        if k["eingriff"] > 2.5:
            p.append(_a("fehler", "Eingriff von außen",
                        f"Der Spin ändert sich bis zu {zahl(k['eingriff'], '.1f')}-mal schneller, als es die Energie "
                        "des Steins ohne äußere Kraft zulässt (bei t = "
                        f"{zahl(k['eingriff_t'], '.1f', 's')}). Wahrscheinlich hat die Hand oder ein Hindernis den Stein "
                        "berührt. Die Zahlen dieser Messung sind nicht vergleichbar.", 3))
        elif k["eingriff"] > 1.6:
            p.append(_a("warnung", "Eingriff von außen",
                        f"Der Spin ändert sich zeitweise {zahl(k['eingriff'], '.1f')}-mal so schnell, wie es die Energie "
                        f"ohne äußere Kraft zulässt (bei t = {zahl(k['eingriff_t'], '.1f', 's')}). Bitte Bild 3 ansehen.", 3))
        else:
            p.append(_a("ok", "Eingriff von außen", "keiner zu erkennen, der Spin ändert sich nie schneller, "
                                                    "als es die Energie erlaubt.", 3))
    if art != "Anstoß" and gueltig(k["E_zunahme"]):
        if k["E_zunahme"] > 1.25:
            p.append(_a("fehler", "Energie",
                        f"Die Energie steigt nach dem Loslassen um {prozent(k['E_zunahme'] - 1)}. Ohne äußere Kraft "
                        "kann sie nur fallen: Eingriff von außen oder die Lage driftet.", 4))
        elif k["E_zunahme"] > 1.08:
            p.append(_a("warnung", "Energie",
                        f"Die Energie steigt nach dem Loslassen zeitweise um {prozent(k['E_zunahme'] - 1)}.", 4))
    if art in ("Umkehr", "keine Umkehr") and gueltig(k["verlust_tr"]):
        bis = "bis zur Umkehr" if art == "Umkehr" else "bis der Spin auf die Hälfte gefallen ist"
        p.append(_a("info", "Verluste", f"{bis} hat der Stein {prozent(k['verlust_tr'])} seiner Energie verloren. "
                                        "Das Modell rechnet ohne Verluste, das ist der Hauptgrund für längere "
                                        "Umkehrzeiten.", 4))

    # Rutschen (Bild 5)
    if gueltig(k["mu_anteil"]):
        status = "fehler" if k["mu_anteil"] > 0.2 else "warnung" if k["mu_anteil"] > 0.03 else "ok"
        p.append(_a(status, "Rollen ohne Rutschen",
                    f"Der Stein bräuchte {prozent(k['mu_anteil'], '.1f')} der Zeit mehr Haftreibung als die "
                    f"angenommenen μ = {zahl(k['mu'], '.1f')} (99 % der Zeit höchstens "
                    f"{zahl(k['mu_99'], '.2f')})."
                    + (" Dann rutscht er, und Rollbedingung, Position und Simulation stimmen nicht."
                       if status != "ok" else ""), 5))

    # Drift (Bild 2)
    if k["ende_ruhig"] and gueltig(k["kipp_ende"], k["roll_ende"]):
        drift = max(abs(k["kipp_ende"]), abs(k["roll_ende"]))
        status = "fehler" if drift > 8 else "warnung" if drift > 3 else "ok"
        p.append(_a(status, "Winkel am Ende",
                    f"In Ruhe am Ende Kippen {zahl(k['kipp_ende'], '+.1f', '°')}, Rollen {zahl(k['roll_ende'], '+.1f', '°')} "
                    "statt 0." + (" Das Gyroskop ist gedriftet oder der Stein liegt an einer schrägen Stelle."
                                  if status != "ok" else ""), 2))

    # Frequenzen (Bild 6)
    # Eine abweichende Frequenz ist ein Hinweis auf das Modell, keine Störung der Messung, deshalb
    # höchstens gelb. Bei schwacher Schwingung ist die gemessene Frequenz unsicher, dann nur blau.
    for name, f, f_modell, amplitude, grenze, mindest in (
            ("Kipp", k["f_kipp"], k["f_kipp_modell"], k["amp_kipp"], 0.05, 1.0),
            ("Roll", k["f_roll"], k["f_roll_modell"], k["amp_roll"], 0.10, 1.5)):
        if not gueltig(f, f_modell):
            continue
        abw = f / f_modell - 1
        text = (f"gemessen {zahl(f, '.2f', 'Hz')}, Modell {zahl(f_modell, '.2f', 'Hz')} "
                f"({zahl(100 * abw, '+.0f', '%')}).")
        if gueltig(amplitude) and amplitude < mindest and abs(abw) > grenze:
            status = "info"
            text += (f" Die {name}schwingung war mit höchstens {zahl(amplitude, '.1f', '°')} zu schwach für eine "
                     "sichere Frequenz.")
        else:
            status = "ok" if abs(abw) <= grenze else "warnung"
            if status != "ok" and name == "Roll":
                text += (" Die Rollfrequenz ist schwer zu messen, weil bei schnellem Spin die Kippfrequenz in den "
                         "Rollwinkel übergreift.")
        p.append(_a(status, f"{name}frequenz", text, 6))

    # Umkehr (Bild 3, 4, 7)
    if art == "Umkehr":
        if gueltig(k["t_nach_umkehr"]) and k["t_nach_umkehr"] < 1.5:
            p.append(_a("warnung", "Messdauer", f"Die Messung endet {zahl(k['t_nach_umkehr'], '.1f', 's')} nach der "
                                                "Umkehr. Länger messen, bis der Stein ruht.", 3))
        if gueltig(k["K_41"], k["K_treib0"]):
            abw = k["K_41"] / k["K_treib0"] - 1
            status = "ok" if abs(abw) <= 0.25 else "warnung" if abs(abw) <= 0.6 else "fehler"
            p.append(_a(status, "Gl. (41) direkt",
                        f"K = {zahl(k['K_41'], '+.3f')}, Modell ({k['mode']}) {zahl(k['K_treib0'], '+.3f')} "
                        f"({zahl(100 * abw, '+.0f', '%')})."
                        + (" Die Kopplung von Spin und Schwingung stimmt mit dem Modell überein." if status == "ok" else ""), 4))
        if not k["fit_ok"]:
            p.append(_a("warnung", "Spinmodell-Fit",
                        f"unplausibel (K = {zahl(k['K_fit'], '+.3f')}, 1 − p = {zahl(k['eins_minus_p_fit'], '.2g')}). "
                        "Die Zahlen aus dem Fit nicht verwenden.", 3))
        if gueltig(k["dt_sim"]):
            v = k["dt_r"] / k["dt_sim"]
            if v < 0.8:
                status, text = "warnung", (f"gemessen {zahl(k['dt_r'], '.2f', 's')}, Simulation ohne Verluste "
                                           f"{zahl(k['dt_sim'], '.2f', 's')}: Die Messung ist schneller, obwohl sie Verluste "
                                           "hat. Startzustand, Modellparameter oder Eingriff prüfen.")
            else:
                status = "ok" if v <= 1.5 else "warnung" if v <= 2.2 else "fehler"
                text = (f"gemessen {zahl(k['dt_r'], '.2f', 's')}, Simulation ohne Verluste {zahl(k['dt_sim'], '.2f', 's')} "
                        f"(Faktor {zahl(v, '.2f')}). Länger als simuliert ist wegen der Verluste zu erwarten.")
            p.append(_a(status, "Umkehrzeit gegen Simulation", text, 7))
        elif gueltig(k["dt_r"]):
            p.append(_a("warnung", "Umkehrzeit gegen Simulation", "Die Messung kehrt um, die Simulation (ohne Verluste) "
                                                                  "im verglichenen Zeitraum nicht.", 7))
    if art == "keine Umkehr" and k["instabil"]:
        p.append(_a("warnung", "Keine Umkehr",
                    f"Der Stein lief in der instabilen Richtung ({richtung_text(k)}), Gl. (46′) sagt eine Umkehr nach "
                    f"{zahl(k['dt_46'], '.1f', 's')} voraus. Der Spin ist vorher durch Reibung stehen geblieben.", 3))
    if art == "Anstoß" and gueltig(k["K_fit"]):
        p.append(_a("info", "Anstoß", "Beim Anstoß sind Spinmodell-Fit und Gl. (41) nur grob, weil die Hand "
                                      "die Schwingung ungleichmäßig anregt. K-Werte daraus nicht verwenden.", 3))
    return p


def zusammenzaehlen(pr):
    return {s: sum(1 for x in pr if x["status"] == s) for s in ("fehler", "warnung", "ok", "info")}


# Texte zu den Bildern

def _befunde(pr, nr):
    return [("a", x["status"], x["titel"], x["text"]) for x in pr if x["bild"] == nr]


def text_bild(nr, k, pr):
    """Die Bausteine 'Was das Bild zeigt', 'Was man erwartet', 'Wenn die Messung abweicht'
    und 'In dieser Messung' zu Bild nr."""
    funktion = {1: _text_rohdaten, 2: _text_winkel, 3: _text_umkehr, 4: _text_spinmodell,
                5: _text_energie, 6: _text_moden, 7: _text_simulation, 8: _text_position}[nr]
    zeigt, erwartet, abweichung, befund = funktion(k)
    bloecke = [("h2", "Was das Bild zeigt")] + [("p", x) for x in zeigt]
    bloecke += [("h2", "Was man physikalisch erwartet")] + [("p", x) for x in erwartet]
    bloecke += [("h2", "Was es bedeutet, wenn die Messung davon abweicht")] + [("b", x) for x in abweichung]
    befunde = befund + _befunde(pr, nr)
    if befunde:
        bloecke += [("h2", "In dieser Messung")] + befunde
    return bloecke


def _text_rohdaten(k):
    grenze = zahl(k["w_grenze"], ".1f")
    zeigt = ["(a) Die drei Drehraten des Gyroskops, schon ins Körpersystem des Steins gedreht und ohne Nullpunkt: "
             "$\\omega_x$ um die lange Achse (Rollen), $\\omega_y$ um die Querachse (Kippen), $\\omega_z$ um die Hochachse. "
             "(b) Die drei Beschleunigungen. Grau hinterlegt ist die Ruhephase, aus der Gyro-Nullpunkt und "
             "Senkrechte bestimmt werden. Die senkrechten Linien sind das Loslassen $t_0$ und die Umkehr $t_r$. "
             "Gezeigt ist die ganze Messung, auch die Zeit vor dem Andrehen."]
    erwartet = ["In Ruhe sind alle Drehraten null und die Beschleunigung ist (0, 0, +9,81) m/s²: Der Sensor misst dann "
                "nur die Schwerkraft. Beim Andrehen steigt $\\omega_z$ steil an, weil der Stein fast waagrecht liegt und der "
                f"Spin fast ganz um die Hochachse geht. Danach schwingen $\\omega_y$ (Kippen, um {zahl(k['f_kipp_modell'], '.1f', 'Hz')}) "
                f"und $\\omega_x$ (Rollen, um {zahl(k['f_roll_modell'], '.1f', 'Hz')}) mit wachsender Amplitude, während "
                "$\\omega_z$ kleiner wird, bis es bei $t_r$ das Vorzeichen wechselt. $a_x$ und $a_y$ zeigen dieselben "
                "Schwingungen, weil der Sensor nicht im Auflagepunkt sitzt und beim Schaukeln mitbeschleunigt wird. "
                f"Alle Werte bleiben weit unter den Messbereichen (±{grenze} rad/s und ±{zahl(k['a_grenze'], '.0f')} m/s²)."]
    abweichung = [
        "Kurven laufen flach am Rand des Messbereichs: Der Sensor war übersteuert, die Spitzen fehlen. Dann in "
        "Board/code.py einen größeren Messbereich einstellen.",
        "Die Drehraten sind in der grauen Ruhephase nicht ruhig: Der Gyro-Nullpunkt ist ungenau, alle Winkel driften "
        "dann langsam weg (zu sehen in Bild 2 am Ende).",
        "Der Betrag der Beschleunigung in Ruhe ist nicht 9,81 m/s²: kleiner Skalenfehler des Sensors. Für die "
        "Auswertung unkritisch, weil die Beschleunigung nur für die Senkrechte in Ruhe gebraucht wird.",
        "Einzelne hohe Spitzen in der Beschleunigung (mehrere g): Stoß, Anschlagen an etwas oder die Hand.",
        "Lücken oder gerade Stücke: Funkverluste, die Auswertung überbrückt sie linear.",
    ]
    return zeigt, erwartet, abweichung, []


def _text_winkel(k):
    richtung = richtung_text(k)
    zeigt = ["(a) Kippwinkel $\\theta_K$: wie hoch die +x-Spitze über der Waagrechten steht (Schwingung von Spitze zu "
             "Spitze). (b) Rollwinkel $\\theta_R$: wie hoch die +y-Seite steht (Schwingung von Seite zu Seite). "
             "(c) Drehwinkel $\\psi$ um die Senkrechte in Umdrehungen. (d) Spin $n = u \\cdot \\omega$, die Drehrate um die "
             "Senkrechte, dünn gemessen und dick über die Schwingungen gemittelt (Gauß-Fenster σ = 0,25 s). Gezeigt ist "
             "nur die Zeit, in der sich der Stein bewegt. Die Winkel kommen aus dem aufintegrierten Gyroskop, "
             "Bezug ist die Lage in der Ruhephase."]
    erwartet = ["Nach Garcia & Hubbard tauscht der Stein Energie zwischen Spin und Schwingung. In der instabilen "
                f"Drehrichtung ({richtung}) wächst die Kippschwingung (a) von kleinen Anfangswerten an, während der Spin (d) "
                "kleiner wird. Bei $t_r$ ist der Spin null und die Schwingung am größten, danach dreht der Stein andersherum "
                "und die Schwingung klingt ab. Der Drehwinkel (c) steigt deshalb bis $t_r$ und fällt danach. In der stabilen "
                "Richtung bleibt die Kippschwingung klein. Dort könnte nur die Rollschwingung den Spin umdrehen, und die ist "
                f"etwa {zahl(abs(k['K_kipp0'] / k['K_roll0']), '.0f')}-mal schwächer, meist bremst die Reibung den Spin "
                "vorher ab. Die Winkel bleiben klein, Kippen unter etwa 10°, Rollen unter etwa 15°, und am Ende, wenn "
                "der Stein ruht, sind sie wieder null."]
    abweichung = [
        "Die Winkel sind am Ende nicht null, obwohl der Stein ruht: Das Gyroskop ist gedriftet (Nullpunkt aus der "
        "Ruhephase ungenau) oder der Stein liegt an einer schrägen Stelle der Unterlage. Wenige Zehntel Grad sind normal.",
        "Die Schwingung wächst nicht, obwohl der Spin in der instabilen Richtung lief: Die Verluste (Reibung, "
        "Rollwiderstand) sind größer als der Antrieb durch den Spin. Das passiert bei langsamem Spin und sehr kleiner "
        "Anfangsschwingung. Der Stein bleibt dann stehen, ohne umzukehren.",
        "Bei schnellem Spin taucht die Kippfrequenz auch im Rollwinkel auf: Das ist Kinematik (die Winkel werden in "
        "einem mitdrehenden System gemessen), keine echte Rollschwingung.",
        "Große Winkel (über 20°) oder ein Sprung: Der Stein wurde angefasst oder ist gegen etwas gestoßen.",
        "Der gemittelte Spin hat Knicke: Eingriff von außen. Ohne äußere Kraft ändert er sich nur glatt.",
    ]
    befund = []
    if gueltig(k["n_i"]) and k["art"] in ("Umkehr", "keine Umkehr"):
        befund.append(("a", "info", "Drehrichtung",
                       f"angedreht mit $n_i$ = {zahl(k['n_i'], '+.2f', 'rad/s')}, also in der "
                       + ("instabilen Richtung: Die Kippschwingung treibt die Umkehr." if k["instabil"] else
                          "stabilen Richtung: Nur die schwache Rollschwingung könnte umkehren.")))
    if gueltig(k["kipp_max"], k["roll_max"]):
        status = "warnung" if k["kipp_max"] > 15 or k["roll_max"] > 25 else "ok"
        befund.append(("a", status, "Größte Winkel", f"Kippen {zahl(k['kipp_max'], '.1f', '°')}, Rollen "
                                                     f"{zahl(k['roll_max'], '.1f', '°')} nach dem Loslassen."))
    return zeigt, erwartet, abweichung, befund


def _text_umkehr(k):
    zeigt = ["(a) Spin n über der Zeit: gemessen (dünn), gemittelt (dick), das angepasste Spinmodell Gl. (45) "
             "(gestrichelt) und die Simulation der vollen Bewegungsgleichungen Gl. (8a) (schwarz), die mit dem gemessenen "
             "Zustand bei $t_0$ startet. $t_0$ ist das Loslassen (größter Spin direkt nach dem Andrehen), $t_r$ der "
             "Nulldurchgang des gemittelten Spins und $\\Delta t_r = t_r - t_0$ die Umkehrzeit. (b) Residuum: Messung minus "
             "Spinmodell. (c) Die Umkehrzeit im Vergleich: gemessen, aus dem Fit des Spinmodells, aus der Simulation, aus "
             "Gl. (44) mit dem K, das zur jeweiligen Amplitude gehört, und aus der Formel Gl. (46′)."]
    erwartet = ["Ohne Verluste folgt der gemittelte Spin $n(t) = n_0 \\tanh(K n_0 (t - t_r)/2)$ (Gl. 45). Er fällt "
                "erst langsam, am schnellsten bei $t_r$, und läuft danach gegen $-n_0$, also gleich schnell in die "
                "Gegenrichtung. Die Umkehrzeit ist $\\Delta t_r = \\ln[(1+\\sqrt{p})^2/(1-p)]\\,/\\,(|K|\\,n_0)$ (Gl. 46′). "
                "Sie ist umgekehrt proportional zur Drehrate und hängt nur logarithmisch davon ab, welcher Anteil 1 − p der "
                "Energie beim Loslassen schon in der Schwingung steckt.",
                "Gl. (46′) gilt für kleine Schwingungen. Bei mehreren Grad Ausschlag ist |K| kleiner (Bild 4c), die Umkehr "
                "dauert dann länger. Die Simulation und Gl. (44) mit K(Amplitude) enthalten das. Verluste kennt keine der "
                "Rechnungen. An einem echten Stein erwartet man deshalb: Gl. (46′) < Simulation ≈ Gl. (44) mit K(Amplitude) "
                "< Messung."]
    abweichung = [
        "Messung langsamer als die Simulation: Energie geht durch Reibung am Auflagepunkt und Rollwiderstand verloren. "
        "Die Schwingung wächst langsamer, und je länger die Umkehr dauert, desto mehr fällt das ins Gewicht.",
        "Simulation langsamer als Gl. (46′): Nichtlinearität, bei großem Ausschlag ist |K| kleiner. Liegt Gl. (44) mit "
        "K(Amplitude) nahe an der Simulation, ist genau das der Grund.",
        "Nach der Umkehr erreicht der Spin nur einen Bruchteil von $n_i$, statt fast wieder $-n_0$: ebenfalls Verluste.",
        "Das Residuum (b) hat eine S-Form: Die tanh-Form passt nicht ganz, weil die Energie nicht erhalten bleibt. "
        "K aus dem Fit ist dann nur ein effektiver Wert, deutlich kleiner als das K aus Gl. (41).",
        "Messung schneller als die Simulation oder ein Knick im Spin: Eingriff von außen, Rutschen, ein falscher "
        "Startzustand bei $t_0$ (Hand noch am Stein) oder falsche Modellparameter (Schwerpunkt, Kielwinkel).",
        "Große Unsicherheit von $\\Delta t_r$: $t_0$ ist schlecht bestimmt (die Hand hat den Stein lange begleitet) oder "
        "der Spin pendelt lange um null.",
    ]
    befund = []
    art = k["art"]
    if art == "Umkehr":
        befund.append(("a", "info", "Umkehrzeit",
                       f"$\\Delta t_r$ = {zahl(k['dt_r'], '.2f')} ± {zahl(k['dt_r_fehler'], '.2f', 's')}, angedreht mit "
                       f"$n_i$ = {zahl(k['n_i'], '+.2f', 'rad/s')}. Gl. (46′): {zahl(k['dt_46'], '.2f', 's')}, Gl. (44) mit "
                       f"K(Amplitude): {zahl(k['dt_44A'], '.2f', 's')}, Simulation: {zahl(k['dt_sim'], '.2f', 's')}."))
        if gueltig(k["n_nach"], k["n_i"]):
            befund.append(("a", "info", "Spin nach der Umkehr",
                           f"höchstens {zahl(k['n_nach'], '+.2f', 'rad/s')}, das sind {prozent(abs(k['n_nach'] / k['n_i']))} "
                           "von $n_i$. Ohne Verluste wären es fast 100 %."))
    elif art == "keine Umkehr":
        if k["instabil"]:
            befund.append(("a", "info", "Keine Umkehr",
                           f"Der Spin ist nach {zahl(k['halbwertszeit'], '.1f', 's')} auf die Hälfte gefallen. Aus dem "
                           f"gleichmäßigen Abfall folgt ein bremsendes Reibmoment von etwa "
                           f"{zahl(k['tau_R_abfall'], '.0f', 'µN·m')}."))
        else:
            befund.append(("a", "ok", "Keine Umkehr",
                           "Der Stein lief in der stabilen Richtung, da erwartet man keine schnelle Umkehr."))
    elif art == "Anstoß":
        befund.append(("a", "info", "Anstoß",
                       f"Ohne Spin angestoßen, der Spin baut sich von selbst auf bis {zahl(k['n_max_anstoss'], '+.2f', 'rad/s')}. "
                       "Erwartet: Eine Kippschwingung erzeugt Spin mit dem Vorzeichen von $K_\\mathrm{Kippen}$ "
                       f"({'n < 0' if k['K_kipp0'] < 0 else 'n > 0'}), eine Rollschwingung viel schwächer in der "
                       "Gegenrichtung. Der Spin baut sich also in der stabilen Richtung auf."))
    if art == "Umkehr" and gueltig(k["K_fit"]):
        befund.append(("a", "info" if k["fit_ok"] else "warnung", "Spinmodell-Fit",
                       f"K = {zahl(k['K_fit'], '+.3f')}, $\\varepsilon_\\mathrm{{rms}}$ = {zahl(k['eps_fit'], '.3f')}. "
                       "Der Fit-K ist ein effektiver Wert, der Verluste und Nichtlinearität mit enthält."))
    return zeigt, erwartet, abweichung, befund


def _text_spinmodell(k):
    zeigt = ["(a) Über die Schwingungen gemittelte Energien: gesamt E, im Spin $I_3 n^2/2$ und in der Schwingung "
             "$E_0 = E - I_3 n^2/2$ (Gl. 43). (b) Direkter Test von Gl. (41): das Drehmoment um die Senkrechte "
             "$I_3\\,dn/dt$ gegen die Schwingungsenergie $E_0$, die Punkte nach der Zeit eingefärbt. Dazu die Gerade durch "
             "den Ursprung (Steigung K), die Gerade mit Achsenabschnitt (der Achsenabschnitt ist ein zusätzliches "
             "Reibmoment auf den Spin) und die Geraden des Modells. (c) K aus dem Modell abhängig von der "
             "Schwingungsamplitude, mit den gemessenen Amplituden und den K-Werten aus der Messung."]
    erwartet = ["Ohne Verluste ist E konstant. $E_0$ wächst auf Kosten der Spinenergie, bei $t_r$ steckt fast alles in der "
                "Schwingung ($E_0 \\approx E$), danach fließt die Energie zurück in den Spin. Gl. (41) sagt: Das über die "
                "Schwingungen gemittelte Drehmoment ist $K E_0$. Die Punkte in (b) liegen also auf einer Geraden durch den "
                f"Ursprung, deren Steigung das K der treibenden Schwingung ist (hier {k['mode']}, "
                f"K = {zahl(k['K_treib0'], '+.3f')} bei kleiner Amplitude). Bei größeren Ausschlägen wird |K| kleiner (c)."]
    abweichung = [
        "E fällt deutlich: Verluste. $E_0$ erreicht bei $t_r$ dann nur einen Teil der Anfangsenergie, die Schwingung "
        "bleibt kleiner und die Umkehr dauert länger als vorhergesagt.",
        "E steigt nach dem Loslassen: Energie von außen (Hand, Stoß), oder die Lage driftet und verfälscht die "
        "Lageenergie.",
        "Die Punkte in (b) liegen auf der Geraden mit dem Modell-K: Die Kopplung von Spin und Schwingung ist richtig "
        "verstanden. Eine Abweichung der Umkehrzeit liegt dann nicht an K, sondern an der Energiebilanz.",
        "Die Gerade hat einen Achsenabschnitt: Zusätzlich zum Drehmoment aus der Schwingung bremst ein Reibmoment den "
        "Spin direkt (Bohrreibung im Auflagepunkt).",
        "Die Steigung ist kleiner als das Modell-K: große Ausschläge (c), oder Modellparameter wie Schwerpunkthöhe "
        "und Kielwinkel weichen vom echten Stein ab.",
        "Schleifen oder breite Streuung in (b): Die Mittelung über die Schwingungen reicht nicht, oder $E_0$ ist falsch, "
        "weil der Stein rutscht.",
    ]
    befund = []
    if gueltig(k["E_t0"]):
        text = f"beim Loslassen E = {zahl(k['E_t0'], '.2f', 'mJ')}, davon $E_0$ = {zahl(k['E0_t0'], '.3f', 'mJ')} in der Schwingung"
        if k["art"] == "Umkehr" and gueltig(k["E_tr"]):
            text += (f". Bei $t_r$ ist E = {zahl(k['E_tr'], '.2f', 'mJ')} und $E_0$ = {zahl(k['E0_tr'], '.2f', 'mJ')}, ohne "
                     f"Verluste wären es {zahl(k['E_t0'], '.2f', 'mJ')}")
        if gueltig(k["E_halbwert"]):
            text += f". Die Energie halbiert sich etwa alle {zahl(k['E_halbwert'], '.1f', 's')}"
        befund.append(("a", "info", "Energiebilanz", text + "."))
    if gueltig(k["tau_R"], k["delta"]):
        befund.append(("a", "info", "Wohin die Energie geht",
                       f"Aus dE/dt = −τ_R |n| − 2δ $E_0$ folgen ein Reibmoment auf den Spin von τ_R ≈ "
                       f"{zahl(k['tau_R'], '.0f', 'µN·m')} und eine Dämpfung der Schwingung von δ ≈ {zahl(k['delta'], '.2f', '1/s')}. "
                       f"Etwa {prozent(k['anteil_reibung'])} des Verlusts gehen über die Reibung am Spin, der Rest über die "
                       "Dämpfung der Schwingung, und die bremst die Umkehr am stärksten."))
    if gueltig(k["tau_41"]) and k["art"] == "Umkehr":
        befund.append(("a", "info", "Gl. (41) mit Achsenabschnitt",
                       f"K = {zahl(k['K_41b'], '+.3f')}, Reibmoment {zahl(k['tau_41'], '.0f', 'µN·m')}."))
    if gueltig(k["amp_treib"], k["K_A"]):
        befund.append(("a", "info", "Amplitude",
                       f"Die {k['mode']}schwingung erreicht {zahl(k['amp_treib'], '.1f', '°')}. Dort ist K nach dem Modell "
                       f"{zahl(k['K_A'], '+.3f')} statt {zahl(k['K_treib0'], '+.3f')}. Aus der gemessenen Umkehrzeit folgt "
                       f"ein effektives |K| = {zahl(k['K_eff'], '.3f')}."))
    return zeigt, erwartet, abweichung, befund


def _text_energie(k):
    zeigt = ["(a) Die Energie, aufgeteilt in Drehung $\\omega^T J \\omega/2$, Bewegung des Schwerpunkts "
             "$M v^2/2$ (aus der Rollbedingung $v = r \\times \\omega$) und Lageenergie $M g h$, dazu die Summe. "
             "(b) Die Schwingungsenergie $E_0$ logarithmisch, aufgeteilt in Kipp- und Rollschwingung, mit der "
             "Rutschgrenze $E_\\mathrm{ms}$ nach Gl. (22). (c) Das Verhältnis von Tangential- zu Normalkraft am "
             "Auflagepunkt, das der Stein braucht, um ohne Rutschen zu rollen, und die angenommene Haftreibung "
             f"μ = {zahl(k['mu'], '.1f')}."]
    erwartet = ["Die Drehenergie ist der größte Teil (Spin). Schwerpunktbewegung und Lageenergie sind klein, weil sich "
                "der Schwerpunkt kaum bewegt. Die Summe fällt durch Verluste langsam und glatt ab. Kipp- und "
                "Rollenergie zusammen sind bei kleinen Winkeln gleich $E_0$. Solange $E_0$ unter $E_\\mathrm{ms}$ "
                f"(hier {zahl(k['E_ms'], '.2f', 'mJ')}) und das Kraftverhältnis unter μ bleibt, rollt der Stein ohne zu "
                "rutschen, und alle Modelle hier gelten."]
    abweichung = [
        "Das nötige Kraftverhältnis liegt über μ: Der Stein rutscht zeitweise. Dann gilt die Rollbedingung nicht, "
        "Schwerpunktbewegung, Position und Simulation werden ungenau, und Rutschen verbraucht zusätzlich Energie. "
        "μ ist nicht gemessen, sondern angenommen (REIBUNG_ANGENOMMEN in auswerten_v2.py).",
        "Spitzen in der ungemittelten Summe: Rauschen der Drehrate (die Energie geht mit $\\omega^2$) oder kurze Stöße.",
        "Kipp- und Rollenergie zusammen deutlich anders als $E_0$: große Winkel, dort gilt die Aufteilung für kleine "
        "Schwingungen nicht mehr.",
        "Die Lageenergie bleibt am Ende nicht bei null: Die Senkrechte driftet oder der Stein liegt schräg.",
    ]
    befund = []
    if gueltig(k["E0_max"]):
        status = "warnung" if k["E0_max"] > k["E_ms"] else "ok"
        befund.append(("a", status, "Schwingungsenergie",
                       f"höchstens {zahl(k['E0_max'], '.2f', 'mJ')}, Rutschgrenze {zahl(k['E_ms'], '.2f', 'mJ')}."))
    return zeigt, erwartet, abweichung, befund


def _text_moden(k):
    zeigt = ["(a, b) Spektrogramme der Kipp- und der Rollschwingung: Frequenz über der Zeit, dunkel heißt starke "
             "Schwingung. Ausgewertet wird in Modalkoordinaten, also schon um den Kielwinkel entkoppelt. Gestrichelt sind "
             "die Frequenzen des linearen Modells (kleine Winkel, ohne Spin). (c) Die Amplituden beider Schwingungen "
             "(Hüllkurven) logarithmisch, dazu die angepasste Exponentialfunktion $A_0 e^{\\gamma t}$."]
    erwartet = [f"Die Kippschwingung liegt bei {zahl(k['f_kipp_modell'], '.2f', 'Hz')}, die Rollschwingung bei "
                f"{zahl(k['f_roll_modell'], '.2f', 'Hz')}. Die treibende Schwingung wächst bis zur Umkehr exponentiell, im "
                "logarithmischen Bild (c) also als Gerade. Aus Gl. (41) und der Energieerhaltung folgt "
                "$dE_0/dt = -K n E_0$: Die Schwingungsenergie wächst mit der Rate |K| n, die Amplitude mit "
                "$\\gamma = |K| \\bar{n}/2$, wobei $\\bar{n}$ der mittlere Spin während der Anpassung ist. "
                "Nach der Umkehr klingt die Schwingung wieder ab."]
    abweichung = [
        "Kippfrequenz niedriger als im Modell: großer Ausschlag. Die Unterseite ist zum Rand hin weniger stark gekrümmt, "
        f"die Rückstellung wird weicher (Krümmungsradius {zahl(k['rho_x_mm'], '.0f', 'mm')} in der Mitte, kleiner daneben). "
        "Bleibt die Abweichung auch bei kleinen Winkeln, stimmen Trägheitsmoment oder Form nicht.",
        "Rollfrequenz weicht ab: Sie hängt empfindlich an der Schwerpunkthöhe a, weil die Rückstellung nur mit "
        f"$\\rho_y - a$ = {zahl(k['rho_y_mm'] - k['a_mm'], '.1f', 'mm')} wirkt. 1 mm mehr in a ändert die Rollfrequenz um "
        f"{zahl(k['f_roll_pro_mm'], '+.0f', '%')}. Eine gut gemessene Rollfrequenz ist deshalb ein Test für den Schwerpunkt "
        "aus Fusion.",
        "Wachstumsrate kleiner als $|K| \\bar{n}/2$: Ein Teil des Antriebs geht in Dämpfung (Rollwiderstand, "
        "Reibung), dazu wird |K| bei großen Ausschlägen kleiner.",
        "Kippfrequenz auch im Rollspektrum: Kinematik bei schnellem Spin. Breite, verschmierte Linien: Die Frequenz "
        "ändert sich mit der Amplitude.",
    ]
    befund = []
    if gueltig(k["gamma"], k["gamma_erw"]) and k["art"] == "Umkehr":
        verhaeltnis = k["gamma"] / k["gamma_erw"]
        status = "ok" if 0.7 <= verhaeltnis <= 1.3 else "warnung"
        befund.append(("a", status, "Wachstum",
                       f"Die {'Kipp' if k['gamma_mode'] == 'kipp' else 'Roll'}schwingung wächst mit γ = "
                       f"{zahl(k['gamma'], '.2f', '1/s')}. Ohne Verluste und bei kleiner Amplitude wären es "
                       f"{zahl(k['gamma_erw'], '.2f', '1/s')} (mittlerer Spin {zahl(k['gamma_n_mittel'], '.2f', 'rad/s')}), "
                       f"gemessen sind also {prozent(verhaeltnis)} davon."))
    return zeigt, erwartet, abweichung, befund


def _text_simulation(k):
    zeigt = ["(a) Spin gemessen und simuliert, ab dem Loslassen. Die Simulation löst die vollen Bewegungsgleichungen des "
             "rollenden Körpers (Gl. 8a) ohne Verluste und startet mit der gemessenen Lage und Drehrate bei $t_0$. Grau "
             "hinterlegt ist der Bereich, über den $\\varepsilon_\\mathrm{rms}$ (Gl. 54) gebildet wird. (b) Schwingungsenergie "
             "$E_0$ gemessen und simuliert. (c, d) Kipp- und Rollwinkel in den ersten 2,5 s nach $t_0$, Schwingung für "
             "Schwingung."]
    erwartet = ["Am Anfang stimmen Messung und Simulation Schwingung für Schwingung überein: gleiche Frequenz, gleiche "
                "Phase, gleiche Amplitude. Mit der Zeit laufen sie auseinander, weil in der Simulation keine Energie "
                "verloren geht. Ihre Schwingung wächst stärker, sie kehrt früher um und dreht danach mit fast vollem Spin "
                "zurück. $\\varepsilon_\\mathrm{rms}$ unter etwa 0,2 ist eine gute Übereinstimmung."]
    abweichung = [
        "Schon in den ersten Schwingungen läuft die Phase auseinander: Die Frequenz im Modell stimmt nicht "
        "(Trägheitsmoment, Schwerpunkt, Form der Unterseite) oder der Ausschlag ist so groß, dass die Frequenz sinkt.",
        "Die Simulation startet anders als die Messung: Der Zustand bei $t_0$ ist ungenau, z. B. weil die Hand den Stein "
        "noch berührt hat. Weil $\\Delta t_r$ logarithmisch von der Anfangsschwingung abhängt, ändert schon ein kleiner "
        "Fehler dort die Umkehrzeit.",
        "$E_0$ wächst in der Simulation viel stärker als gemessen: die fehlenden Verluste.",
        "Die Messung kehrt um, die Simulation nicht (oder umgekehrt): Eingriff von außen, Rutschen, oder der Stein liegt "
        "nahe an der Grenze zwischen Umkehr und keiner Umkehr.",
    ]
    befund = []
    if gueltig(k["eps_sim"]):
        status = "ok" if k["eps_sim"] < 0.2 else "info"
        befund.append(("a", status, "Übereinstimmung",
                       f"$\\varepsilon_\\mathrm{{rms}}$ = {zahl(k['eps_sim'], '.2f')} über {zahl(k['sim_vergleich_s'], '.1f', 's')}."
                       + ("" if status == "ok" else " Bei Messungen mit Umkehr ist das wegen der Verluste meist mehr als 0,2.")))
    if gueltig(k["sim_drift"]):
        befund.append(("a", "ok" if k["sim_drift"] < 1e-3 else "warnung", "Rechengenauigkeit",
                       f"Die Energie der Simulation schwankt nur um {zahl(k['sim_drift'], '.0e')}, die Simulation selbst "
                       "rechnet also sauber." if k["sim_drift"] < 1e-3 else
                       f"Die Energie der Simulation schwankt um {zahl(k['sim_drift'], '.0e')}, zu viel."))
    return zeigt, erwartet, abweichung, befund


def _text_position(k):
    zeigt = ["(a) Der Weg des Sensors auf dem Tisch von oben, nach der Zeit eingefärbt. Berechnet aus der Rollbedingung: "
             "Beim Rollen ohne Gleiten dreht sich der Stein in jedem Moment um den Auflagepunkt p, der Sensor am Ort s "
             "bewegt sich mit $v = \\omega \\times (s - p)$. (b) x und y über der Zeit. x zeigt in die Richtung, in die die "
             "lange Achse bei der Kalibrierung zeigte."]
    erwartet = ["Ein rollender Stein wandert nur wenig: Die Bahn besteht aus kleinen Bögen und Schleifen, der Abstand vom "
                "Ort beim Loslassen bleibt bei wenigen Zentimetern. Wenn der Stein ruht, bleibt auch die Position stehen."]
    abweichung = [
        "Lange gerade Strecken oder viele Zentimeter: Der Stein ist gerutscht oder wurde geschoben. Dann gilt die "
        "Rollbedingung nicht und die Position ist falsch.",
        "Die Position läuft weiter, obwohl der Stein ruht: Ohne Drehung kommt keine Geschwindigkeit heraus, dann ist "
        "der Gyro-Nullpunkt falsch.",
        "Zum Prüfen kann man die Messung von oben filmen und die Bahn vergleichen.",
    ]
    befund = []
    if gueltig(k["weg_mm"]):
        status = "warnung" if k["abstand_max_mm"] > 150 else "ok"
        befund.append(("a", status, "Weg",
                       f"ab dem Loslassen insgesamt {zahl(k['weg_mm'], '.0f', 'mm')}, am Ende "
                       f"{zahl(k['abstand_ende_mm'], '.0f', 'mm')} vom Ort beim Loslassen entfernt, zwischendurch höchstens "
                       f"{zahl(k['abstand_max_mm'], '.0f', 'mm')}."))
    return zeigt, erwartet, abweichung, befund


# Warum Messung und Modell nicht übereinstimmen

def text_abweichungen(k, pr):
    b = [("h1", "Warum Messung und Modell nicht übereinstimmen"),
         ("p", "Die Rechnung nach Garcia & Hubbard macht drei Vereinfachungen: kleine Schwingungen (K konstant), keine "
               "Verluste und Rollen ohne Gleiten. Dazu kommen Messfehler und ein Modell des Steins, das nicht perfekt ist. "
               "Wie viel davon in dieser Messung steckt, lässt sich aus den Zahlen abschätzen.")]
    art = k["art"]
    stoerungen = [x for x in pr if x["status"] == "fehler"]
    if stoerungen:
        b.append(("a", "fehler", "Zuerst: Die Messung ist gestört",
                  " ".join(f"{x['titel']}: {x['text']}" for x in stoerungen)))
    if art == "Umkehr" and gueltig(k["dt_46"], k["dt_r"]):
        b.append(("h2", "Was die Rechnungen ohne Verluste sagen"))
        text = f"Gl. (46′) mit K für kleine Schwingungen gibt {zahl(k['dt_46'], '.2f', 's')}."
        if gueltig(k["dt_sim"]):
            text += (f" Die Simulation mit den vollen Gleichungen, aber ohne Verluste, gibt {zahl(k['dt_sim'], '.2f', 's')} "
                     f"({zahl(k['dt_sim'] - k['dt_46'], '+.2f', 's')}). In ihr wandert fast die ganze Energie in die "
                     "Schwingung, die dadurch groß wird, und bei großem Ausschlag ist |K| kleiner.")
        if gueltig(k["dt_44A"]):
            text += (f" Gl. (44) mit dem K, das zur jeweiligen Amplitude gehört, gibt {zahl(k['dt_44A'], '.2f', 's')}. "
                     "Liegt das nahe an der Simulation, ist genau das der Grund für den Unterschied zu Gl. (46′).")
        b.append(("p", text))
        if gueltig(k["K_41"], k["K_eff"]):
            b.append(("h2", "Was die Messung selbst zeigt"))
            text = (f"Der direkte Test von Gl. (41) (Bild 4b) gibt K = {zahl(k['K_41'], '+.3f')}. Das Modell sagt bei kleiner "
                    f"Schwingung {zahl(k['K_treib0'], '+.3f')}"
                    + (f" und bei der gemessenen Amplitude von {zahl(k['amp_treib'], '.1f', '°')} nur "
                       f"{zahl(k['K_A'], '+.3f')}" if gueltig(k["K_A"], k["amp_treib"]) else "")
                    + f". Aus der gemessenen Umkehrzeit folgt dagegen ein effektives |K| von nur {zahl(k['K_eff'], '.3f')}. "
                    "Gl. (46′) folgt aus Gl. (41) zusammen mit der Energieerhaltung. Stimmt Gl. (41) und dauert die Umkehr "
                    "trotzdem länger, liegt es an der Energieerhaltung: ")
            if gueltig(k["E0_max"], k["E_t0"]):
                text += (f"Die Schwingung erreicht höchstens $E_0$ = {zahl(k['E0_max'], '.2f', 'mJ')}, ohne Verluste flössen "
                         f"fast die ganzen {zahl(k['E_t0'], '.2f', 'mJ')} in sie hinein.")
            else:
                text += "Die Schwingung bekommt weniger Energie, als ohne Verluste in sie flösse."
            if gueltig(k["K_A"]) and abs(k["K_41"]) > 1.3 * abs(k["K_A"]):
                text += (" Bemerkenswert: Die Abnahme von K mit der Amplitude, die das Modell vorhersagt, zeigt sich hier "
                         "kaum. Dann bremsen eher die Verluste als die Nichtlinearität.")
            b.append(("p", text))
        b.append(("h2", "Verluste"))
        text = f"Bis zur Umkehr hat der Stein {prozent(k['verlust_tr'])} seiner Energie verloren"
        if gueltig(k["n_nach"]):
            text += (f", und nach der Umkehr dreht er nur mit {prozent(abs(k['n_nach'] / k['n_i']))} des Anfangsspins "
                     "zurück (ohne Verluste fast 100 %)")
        text += ". "
        if gueltig(k["E_halbwert"]):
            text += (f"Die Energie halbiert sich etwa alle {zahl(k['E_halbwert'], '.1f', 's')}, bei diesem Spin also etwa "
                     f"alle {zahl(k['E_halbwert'] * abs(k['n_i']) / (2 * np.pi), '.1f')} Umdrehungen. ")
        if gueltig(k["tau_R"], k["delta"]):
            text += (f"Sie geht zu etwa {prozent(1 - k['anteil_reibung'])} über die Dämpfung der Schwingung "
                     f"(δ ≈ {zahl(k['delta'], '.2f', '1/s')}) und zu {prozent(k['anteil_reibung'])} über ein Reibmoment auf "
                     f"den Spin (τ_R ≈ {zahl(k['tau_R'], '.0f', 'µN·m')}). Die gedämpfte Schwingung wächst langsamer, "
                     "deshalb dauert die Umkehr länger.")
        b.append(("p", text))
        if gueltig(k["dt_sim"]):
            gesamt, nl, vl = k["dt_r"] - k["dt_46"], k["dt_sim"] - k["dt_46"], k["dt_r"] - k["dt_sim"]
            b.append(("p", f"Grob aufgeteilt: Von der ganzen Abweichung zwischen Gl. (46′) und Messung "
                           f"({zahl(gesamt, '+.2f', 's')}) zeigt die Simulation {zahl(nl, '+.2f', 's')} schon ohne Verluste, "
                           f"{zahl(vl, '+.2f', 's')} kommen von den Verlusten und allem anderen, was die Simulation nicht kennt. "
                           "Das ist nur ein Anhaltspunkt: Mit Verlusten bleibt die echte Schwingung kleiner als in der "
                           "Simulation, |K| sinkt weniger, und der Anteil der Verluste ist eher größer."))
        b.append(("h2", "Anfangsschwingung"))
        b.append(("p", f"$\\Delta t_r$ hängt logarithmisch vom Energieanteil 1 − p = {zahl(k['eins_minus_p'], '.3f')} ab, der "
                       "beim Loslassen schon in der Schwingung steckt. Mit doppelt so viel Anfangsschwingung wäre die Umkehr "
                       f"nach Gl. (46′) {prozent(1 - k['dt_46_doppelt'] / k['dt_46']) if gueltig(k['dt_46_doppelt']) else '–'} "
                       f"kürzer, mit halb so viel {prozent(k['dt_46_halb'] / k['dt_46'] - 1)} länger. Weil der Stein von Hand "
                       "angedreht wird, schwankt 1 − p von Wurf zu Wurf. Das ist neben der Drehrate $n_i$ ein Hauptgrund, "
                       "warum Wiederholungen nicht gleich ausgehen."))
    elif art == "keine Umkehr":
        if k["instabil"]:
            b.append(("p", f"Der Stein lief in der instabilen Richtung, Gl. (46′) sagt eine Umkehr nach "
                           f"{zahl(k['dt_46'], '.1f', 's')} voraus, die Simulation ohne Verluste nach "
                           f"{zahl(k['dt_sim'], '.1f', 's')}. Gemessen ist der Spin aber nach "
                           f"{zahl(k['halbwertszeit'], '.1f', 's')} auf die Hälfte gefallen und dann stehen geblieben. "
                           "Die Reibung hat den Spin verbraucht, bevor die Schwingung groß genug wurde. Das begünstigen ein "
                           f"langsamer Spin ($n_i$ = {zahl(k['n_i'], '+.2f', 'rad/s')}) und eine sehr kleine Anfangsschwingung "
                           f"(1 − p = {zahl(k['eins_minus_p'], '.3f')}): Dann wächst die Schwingung langsam, und die Zeit "
                           "reicht nicht. Aus dem Abfall des Spins folgt ein Reibmoment von etwa "
                           f"{zahl(k['tau_R_abfall'], '.0f', 'µN·m')}. Wer die Umkehr sehen will, dreht schneller an oder "
                           "gibt beim Loslassen etwas Kippschwingung mit."))
        else:
            b.append(("p", "In der stabilen Richtung erwartet man keine schnelle Umkehr. Nur die Rollschwingung mit "
                           f"K = {zahl(k['K_roll0'], '+.3f')} könnte den Spin umdrehen, sehr viel langsamer, und meist bremst "
                           "die Reibung ihn vorher ab. Die Messung passt also zur Erwartung."))
    elif art == "Anstoß":
        b.append(("p", "Beim Anstoß ohne Spin gibt es keine Umkehrzeit. Spinmodell und Gl. (41) sind hier nur grob "
                       "anwendbar: Die Hand regt Kipp- und Rollschwingung ungleichmäßig an, und Verluste lassen die "
                       "Schwingung schnell abklingen. Die Richtung, in die sich der Spin aufbaut, ist aber ein guter Test "
                       "für das Vorzeichen von K."))
    else:
        b.append(("p", "Ohne Drehung gibt es hier nichts zu vergleichen."))

    if art in ("Umkehr", "keine Umkehr"):
        b.append(("h2", "Rollbedingung und Messung"))
        punkte = []
        if gueltig(k["mu_anteil"]):
            punkte.append(f"Rutschen: {prozent(k['mu_anteil'], '.1f')} der Zeit bräuchte der Stein mehr Haftreibung als "
                          f"μ = {zahl(k['mu'], '.1f')}. " + ("Das ist vernachlässigbar." if k["mu_anteil"] < 0.03 else
                                                            "Dann verliert er zusätzlich Energie, und die Rechnung mit "
                                                            "Rollbedingung gilt nicht."))
        if gueltig(k["dt0"]):
            punkte.append(f"Zeitpunkte: $t_0$ ist auf etwa ±{zahl(k['dt0'], '.2f', 's')} bestimmt, weil die Hand den Stein "
                          "beim Loslassen begleitet. Das geht direkt in $\\Delta t_r$ ein.")
        for p in punkte:
            b.append(("b", p))
        b.append(("h2", "Das Modell des Steins"))
        b.append(("p", f"K hängt empfindlich an der Asymmetrie (Kielwinkel {zahl(k['kiel_grad'], '+.2f', '°')}) und an der "
                       f"Schwerpunkthöhe (a = {zahl(k['a_mm'], '.2f', 'mm')}). Nicht im Modell sind der Deckel, ungleich lange "
                       "Stäbe und Abweichungen der gedruckten Form vom Ellipsoid."
                       + (" Gl. (41) direkt (Bild 4b) prüft das: "
                          f"Gemessen ist K = {zahl(k['K_41'], '+.3f')}, das Modell sagt {zahl(k['K_treib0'], '+.3f')}. Passen "
                          "die beiden, ist das Modell des Steins gut genug, und die Abweichungen oben kommen aus der "
                          "Energiebilanz." if gueltig(k["K_41"]) else "")))
    # Überschriften durchnummerieren (je nach Art der Messung fehlen einzelne Abschnitte)
    nummer = 0
    for i, block in enumerate(b):
        if block[0] == "h2":
            nummer += 1
            b[i] = ("h2", f"{nummer}. {block[1]}")
    return b


# Die Berichte

def messbericht(pfad, k, pr, bilder):
    """Der Bericht zu einer Messung. bilder: Liste (nr, titel, zeichner, hoehe)."""
    datum = k["datum"] or ""
    b = Bericht(pfad, f"Auswertung {k['name']}", f"{k['name']} · erstellt {datetime.now():%d.%m.%Y %H:%M} mit auswerten_v2.py")
    b.titel(f"Auswertung {k['name']}",
            f"{(k['person'] or '').capitalize()} · Eisenstab {zahl(k['stab'], 'g', 'mm')}"
            + (f" · gemessen {datum}" if datum else "") + f" · Messrate {zahl(k['rate'], '.1f', 'Hz')}"
            + f" · {zahl(k['dauer'], '.1f', 's')} Daten")

    zeilen = [("Art der Messung", _art_text(k))]
    if k["art"] == "Umkehr":
        zeilen += [("Umkehrzeit gemessen", f"Δt_r = {zahl(k['dt_r'], '.2f')} ± {zahl(k['dt_r_fehler'], '.2f', 's')} "
                                           f"(Loslassen bei {zahl(k['t0'], '.2f', 's')}, Umkehr bei {zahl(k['t_r'], '.2f', 's')})"),
                   ("Vorhergesagt", f"Gl. (46′) {zahl(k['dt_46'], '.2f', 's')} · Gl. (44) mit K(Amplitude) "
                                    f"{zahl(k['dt_44A'], '.2f', 's')} · Simulation {zahl(k['dt_sim'], '.2f', 's')}"),
                   ("K", f"Gl. (41) direkt {zahl(k['K_41'], '+.3f')} · Modell {zahl(k['K_treib0'], '+.3f')} ({k['mode']}, "
                         f"kleine Amplitude) · effektiv aus Δt_r {zahl(np.sign(k['K_treib0']) * k['K_eff'] if gueltig(k['K_eff']) else None, '+.3f')}")]
    if k["art"] in ("Umkehr", "keine Umkehr"):
        zeilen += [("Beim Loslassen", f"n_i = {zahl(k['n_i'], '+.2f', 'rad/s')} · E = {zahl(k['E_t0'], '.2f', 'mJ')} · "
                                      f"Anteil in der Schwingung 1 − p = {zahl(k['eins_minus_p'], '.3f')}")]
    if k["art"] == "keine Umkehr":
        zeilen.append(("Vorhergesagt", f"Umkehr nach Gl. (46′) {zahl(k['dt_46'], '.2f', 's')} · Simulation "
                                       f"{zahl(k['dt_sim'], '.2f', 's')} · gemessen: Spin nach "
                                       f"{zahl(k['halbwertszeit'], '.1f', 's')} halbiert, keine Umkehr"))
    if k["art"] == "Anstoß":
        zeilen.append(("Spin", f"baut sich nach dem Anstoß bei {zahl(k['t0'], '.2f', 's')} von selbst auf bis "
                               f"{zahl(k['n_max_anstoss'], '+.2f', 'rad/s')}"))
    if gueltig(k["verlust_tr"]):
        zeilen.append(("Energieverlust", f"{prozent(k['verlust_tr'])} "
                                         + ("bis zur Umkehr" if k["art"] == "Umkehr" else "bis der Spin halbiert ist")))
    zeilen.append(("Stein (Modell)", f"M = {zahl(k['masse_g'], '.1f', 'g')} · a = {zahl(k['a_mm'], '.2f', 'mm')} · "
                                     f"I₁/I₂/I₃ = {zahl(k['I'][0], '.1f')} / {zahl(k['I'][1], '.1f')} / "
                                     f"{zahl(k['I'][2], '.1f', 'g·cm²')} · Kielwinkel {zahl(k['kiel_grad'], '+.2f', '°')} · "
                                     f"ρ_x = {zahl(k['rho_x_mm'], '.0f', 'mm')}, ρ_y = {zahl(k['rho_y_mm'], '.1f', 'mm')}"))
    b.kasten(zeilen)

    anzahl = zusammenzaehlen(pr)
    b.ueberschrift("Prüfungen auf einen Blick")
    b.absatz(f"{anzahl['ok']} passen, {anzahl['warnung']} auffällig, {anzahl['fehler']} stark abweichend oder gestört, "
             f"{anzahl['info']} Hinweise. Die Zahl in Klammern ist das Bild, in dem man es sieht.",
             farbe=FARBE["grau"], groesse=8.6)
    for x in sorted(pr, key=lambda x: RANG[x["status"]]):
        b.ampel(x["status"], x["titel"] + (f" ({x['bild']})" if x["bild"] else ""), x["text"])

    b.ueberschrift("So liest man diesen Bericht", 2)
    b.absatz("Zu jedem Bild steht, was es zeigt, was man nach der Physik erwartet, was es bedeutet, wenn die Messung "
             "davon abweicht, und was in dieser Messung herauskommt. Punkte: grün passt, gelb auffällig, rot stark "
             "abweichend oder gestört, blau Hinweis. Am Ende steht, warum Messung und Modell nicht übereinstimmen. Die "
             "Gleichungsnummern beziehen sich auf Garcia & Hubbard, Proc. R. Soc. Lond. A 418, 165–197 (1988).",
             groesse=8.6, farbe=FARBE["grau"])

    for nr, titel, zeichner, hoehe in bilder:
        b.neue_seite()
        b.ueberschrift(f"Bild {nr}: {titel}")
        b.bild(zeichner, hoehe)
        b.bloecke(text_bild(nr, k, pr))

    b.neue_seite()
    b.bloecke(text_abweichungen(k, pr))
    b.schliessen()


def _art_text(k):
    art = k["art"]
    if art == "Umkehr":
        return f"Umkehr: in der {'instabilen' if k['instabil'] else 'stabilen'} Richtung angedreht, der Spin kehrt sich um"
    if art == "keine Umkehr":
        return ("keine Umkehr, obwohl in der instabilen Richtung angedreht" if k["instabil"]
                else "keine Umkehr: in der stabilen Richtung angedreht")
    return {"Anstoß": "Anstoß ohne Spin, der Spin baut sich von selbst auf",
            "kein Spin": "bewegt, aber ohne nennenswerten Spin",
            "keine Bewegung": "keine Bewegung"}.get(art, art)


def gesamtbericht(pfad, g, bilder):
    """Der Bericht über alle Messungen. g: die Zahlen aus auswerten.zusammenfassung,
    bilder: Liste (titel, zeichner, hoehe, bausteine)."""
    b = Bericht(pfad, "Gesamtauswertung Wackelstein", f"Gesamtauswertung · erstellt {datetime.now():%d.%m.%Y %H:%M} "
                                                      "mit auswerten_v2.py")
    b.titel("Gesamtauswertung aller Messungen",
            f"{g['anzahl']} Messungen: " + ", ".join(f"{n} × {art}" for art, n in g["arten"].items()))
    b.absatz("Hier stehen alle Messungen nebeneinander. Die Frage ist, warum die Umkehrzeiten von Wurf zu Wurf "
             "verschieden sind und warum sie länger sind als nach Garcia & Hubbard vorhergesagt. Gestörte Messungen "
             "(rote Prüfung im Einzelbericht) sind grau markiert und gehen nicht in die Anpassungen ein.")
    b.ueberschrift("Alle Messungen", 2)
    b.tabelle(["Messung", "Person, Stab", "Art", "$n_i$ / rad/s", "$\\Delta t_r$ / s", "Gl. (46′) / s", "Sim. / s",
               "gem. / Sim.", "Energie weg bis $t_r$", "Prüfungen"],
              g["tabelle"], [1.55, 1.05, 1.15, 0.62, 0.95, 0.66, 0.58, 0.6, 0.72, 0.95], rechts=(3, 4, 5, 6, 7, 8),
              groesse=7.4)
    b.absatz("Prüfungen: Zahl der roten (stark abweichend oder gestört) und gelben (auffällig) Punkte im Einzelbericht "
             "0_bericht.pdf der Messung.", groesse=8.2, farbe=FARBE["grau"])
    if g.get("kernaussagen"):
        b.ueberschrift("Kurz gesagt", 2)
        for text in g["kernaussagen"]:
            b.punkt(text)
    for titel, zeichner, hoehe, bausteine in bilder:
        b.neue_seite()
        b.ueberschrift(titel)
        b.bild(zeichner, hoehe)
        b.bloecke(bausteine)
    if g.get("schluss"):
        b.neue_seite()
        b.bloecke(g["schluss"])
    b.schliessen()


# Texte für den Gesamtbericht

def kernaussagen(g):
    """Die wichtigsten Ergebnisse über alle Messungen in wenigen Sätzen."""
    s = []
    if g["n_ok"] >= 2 and gueltig(g["C"]):
        s.append(f"Die Umkehrzeit hängt vor allem von der Drehrate ab: Das Produkt $|n_i|\\,\\Delta t_r$ liegt bei "
                 f"{g['n_ok']} ungestörten Messungen zwischen {zahl(g['C_min'], '.1f')} und {zahl(g['C_max'], '.1f')} rad "
                 f"(Median {zahl(g['C'], '.1f')} rad). Wer Messungen vergleicht, sollte deshalb $|n_i|\\,\\Delta t_r$ "
                 "vergleichen, nicht $\\Delta t_r$.")
    if gueltig(g["v46_median"]):
        text = f"Gemessen dauert die Umkehr im Median {zahl(g['v46_median'], '.1f')}-mal so lang wie nach Gl. (46′)"
        if gueltig(g["fmess_langsam"], g["fmess_schnell"], g["fsim_langsam"], g["fsim_schnell"]):
            text += (f", bei langsamen und schnellen Würfen ähnlich ({zahl(g['fmess_langsam'], '.1f')} und "
                     f"{zahl(g['fmess_schnell'], '.1f')}). Die Simulation ohne Verluste wird dagegen erst bei schnellen "
                     f"Würfen langsamer ({zahl(g['fsim_langsam'], '.1f')} und {zahl(g['fsim_schnell'], '.1f')}), weil ihre "
                     "Schwingung dann groß wird und |K| sinkt")
        s.append(text + ".")
    if gueltig(g["K41_median"]):
        s.append(f"Gl. (41) gilt: Das gemessene Drehmoment ist $K E_0$ mit K = {zahl(g['K41_median'], '+.2f')} im Median "
                 f"({zahl(g['K41_min'], '+.2f')} bis {zahl(g['K41_max'], '+.2f')}), das Modell sagt "
                 f"{zahl(-g['K0'], '+.2f')} für kleine Schwingungen. Die Kopplung von Spin und Schwingung ist also richtig "
                 "beschrieben. Länger dauert die Umkehr, weil die Energieerhaltung nicht gilt: Die Schwingung bekommt "
                 "nur einen Teil der Energie.")
    if gueltig(g["E_rest_median"], g["T_halb_C"]):
        s.append(f"Bis zur Umkehr sind im Median nur noch {prozent(g['E_rest_median'])} der Anfangsenergie übrig. Die "
                 f"Energie halbiert sich etwa alle {zahl(g['T_halb_C'] / (2 * np.pi), '.1f')} Umdrehungen, bei schnellem "
                 "Spin also schneller. Weil auch die Umkehr bei schnellem Spin schneller ist, verliert jeder Wurf bis zur "
                 "Umkehr ungefähr gleich viel, und der Faktor gegenüber Gl. (46′) bleibt ähnlich.")
    if g["keine_umkehr_instabil"]:
        s.append("Ohne Umkehr trotz instabiler Richtung: " + ", ".join(g["keine_umkehr_instabil"]) + ". Dort hat die "
                 "Reibung den langsamen Spin verbraucht, bevor die Schwingung groß genug war.")
    if g["gestoert"]:
        s.append("Gestört und nicht verwendet: " + ", ".join(name for name, _ in g["gestoert"]) + ".")
    return s


def text_gesamt_umkehrzeiten(g):
    b = [("h2", "Was das Bild zeigt"),
         ("p", "(a) Die gemessene Umkehrzeit aller Messungen mit Umkehr gegen den Betrag der Drehrate beim Loslassen "
               "$|n_i|$, mit Unsicherheit. Offen eingezeichnet die Vorhersagen derselben Würfe: Simulation ohne Verluste "
               "(Quadrate) und Gl. (46′) (Kreise). Gestrichelt die Kurve $C/|n_i|$, angepasst an die Messungen. "
               "Grau: gestörte Messungen. (b) Gemessen gegen vorhergesagt. Auf der Diagonale stimmen beide überein."),
         ("h2", "Was man physikalisch erwartet"),
         ("p", "Nach Gl. (46′) ist $\\Delta t_r$ umgekehrt proportional zur Drehrate. Ist sonst alles gleich, liegen die "
               "Messungen auf einer Hyperbel $C/|n_i|$, das Produkt $|n_i|\\,\\Delta t_r$ ist für alle Würfe gleich. "
               "Ohne Verluste und bei kleinen Schwingungen lägen die Messungen in (b) auf der Diagonale."),
         ("h2", "Was es bedeutet, wenn die Messungen davon abweichen"),
         ("b", "Punkte über der Hyperbel bei großem $|n_i|$: Bei schnellem Spin wird die Schwingung groß, |K| wird "
               "kleiner, die Umkehr dauert länger als $1/|n_i|$ erwarten lässt."),
         ("b", "Verschiedene Umkehrzeiten bei gleichem $|n_i|$: unterschiedliche Anfangsschwingung 1 − p beim Loslassen "
               "(geht logarithmisch ein), unterschiedliche Verluste (Unterlage, Staub, Stelle auf dem Tisch) oder ein "
               "ungenau bestimmtes $t_0$."),
         ("b", "Alle Punkte in (b) oberhalb der Diagonale: Das Modell ist systematisch zu schnell. Bei Gl. (46′) liegt es "
               "an Nichtlinearität und Verlusten, bei der Simulation nur an den Verlusten.")]
    befund = []
    if g["n_ok"] >= 2 and gueltig(g["C"]):
        befund.append(("a", "ok" if g["C_streu"] < 0.15 else "warnung", "Produkt $|n_i|\\,\\Delta t_r$",
                       f"Median {zahl(g['C'], '.1f')} rad, Streuung {prozent(g['C_streu'])} über {g['n_ok']} Messungen."
                       + (" Ausreißer (mehr als 25 % vom Median): " + ", ".join(f"{n} ({zahl(c, '.1f')} rad)" for n, c in
                                                                              g["C_ausreisser"]) + "."
                          if g["C_ausreisser"] else "")))
    if gueltig(g["v46_median"]):
        befund.append(("a", "info", "Gegen Gl. (46′)", f"gemessen im Median {zahl(g['v46_median'], '.2f')}-mal so lang."))
    if gueltig(g["vsim_median"]):
        befund.append(("a", "info", "Gegen die Simulation",
                       f"gemessen im Median {zahl(g['vsim_median'], '.2f')}-mal so lang (von {zahl(g['vsim_min'], '.2f')} "
                       f"bis {zahl(g['vsim_max'], '.2f')})."))
    if befund:
        b += [("h2", "In diesen Messungen")] + befund
    return b


def text_gesamt_ursachen(g):
    b = [("h2", "Was das Bild zeigt"),
         ("p", "(a) Das effektive |K|, das aus der gemessenen Umkehrzeit folgt: "
               "$|K_\\mathrm{eff}| = \\ln[(1+\\sqrt{p})^2/(1-p)] / (|n_0|\\,\\Delta t_r)$, gegen die größte Amplitude der "
               "Kippschwingung. Dazu |K| aus dem Modell abhängig von der Amplitude. Kreuze: |K| aus dem direkten Test von "
               "Gl. (41). (b) Wie viel länger die Umkehr dauert als nach Gl. (46′), für die Messung und für die Simulation "
               "ohne Verluste, gegen die Drehrate. (c) Die Halbwertszeit der Energie gegen die Drehrate, mit einer Kurve "
               "$C/|n_i|$."),
         ("h2", "Was man physikalisch erwartet"),
         ("p", "Ohne Verluste ist $|K_\\mathrm{eff}|$ in (a) so groß wie das Modell-K zwischen kleiner und größter "
               "Amplitude, und die Kreuze aus Gl. (41) liegen ebenfalls dort. In (b) zeigt die Simulation, wie stark allein "
               "die Nichtlinearität bremst: Bei schnellem Spin wird die Schwingung groß und |K| klein. Ohne Verluste lägen "
               "die Messungen auf den Quadraten. In (c) gäbe es ohne Verluste nichts zu zeigen."),
         ("h2", "Was es bedeutet, wenn die Messungen davon abweichen"),
         ("b", "$|K_\\mathrm{eff}|$ deutlich unter der Modellkurve, die Kreuze aus Gl. (41) aber beim Modellwert: Die "
               "Kopplung von Spin und Schwingung stimmt, nur die Energieerhaltung nicht. Die Umkehr wird von Verlusten "
               "gebremst."),
         ("b", "Der Faktor in (b) wächst bei der Messung mit dem Spin wie bei der Simulation: Die Nichtlinearität erklärt "
               "die lange Umkehr. Bleibt er gleich, während die Simulation steigt: Die Verluste bremsen, und sie wachsen "
               "mit dem Spin."),
         ("b", "Die Punkte in (c) folgen $C/|n_i|$: Der Stein verliert pro Umdrehung etwa denselben Anteil seiner "
               "Energie. Das passt zu Reibung im Auflagepunkt, der bei jeder Umdrehung einmal um den Stein herumwandert. "
               "Eine feste Halbwertszeit hieße dagegen Dämpfung unabhängig vom Spin, etwa durch Luft.")]
    befund = []
    if gueltig(g["Keff_median"], g["K0"]):
        text = (f"$|K_\\mathrm{{eff}}|$ im Median {zahl(g['Keff_median'], '.2f')}, das Modell gibt bei kleiner Amplitude "
                f"{zahl(g['K0'], '.2f')}")
        if gueltig(g["K41_median"]):
            text += f", der direkte Test von Gl. (41) {zahl(abs(g['K41_median']), '.2f')}"
        befund.append(("a", "info", "Effektives K", text + "."))
    if gueltig(g["fmess_langsam"], g["fmess_schnell"], g["fsim_langsam"], g["fsim_schnell"]):
        befund.append(("a", "info", "Faktor gegenüber Gl. (46′)",
                       f"Messung: langsame Würfe ($|n_i|$ < {zahl(g['n_grenze'], '.1f', 'rad/s')}) "
                       f"{zahl(g['fmess_langsam'], '.2f')}, schnelle {zahl(g['fmess_schnell'], '.2f')}. Simulation: "
                       f"{zahl(g['fsim_langsam'], '.2f')} und {zahl(g['fsim_schnell'], '.2f')}."))
    if gueltig(g["T_halb_C"]):
        befund.append(("a", "info", "Energieverlust",
                       f"Halbwertszeit mal Drehrate im Median {zahl(g['T_halb_C'], '.1f', 'rad')} (Streuung "
                       f"{prozent(g['T_halb_streu'])}), die Energie halbiert sich also etwa alle "
                       f"{zahl(g['T_halb_C'] / (2 * np.pi), '.1f')} Umdrehungen."))
    if gueltig(g["tauR_median"]):
        text = (f"Reibmoment auf den Spin aus der Energiebilanz: Median {zahl(g['tauR_median'], '.0f', 'µN·m')} "
                f"({zahl(g['tauR_min'], '.0f')} bis {zahl(g['tauR_max'], '.0f', 'µN·m')})")
        if g["tauR_abfall"]:
            text += ("; aus dem Abfall des Spins bei Messungen ohne Umkehr: "
                     + ", ".join(zahl(x, '.0f', 'µN·m') for x in g["tauR_abfall"]))
        befund.append(("a", "info", "Reibung", text + ". Ein einzelner sehr großer Wert gehört meist zu einem Wurf, bei "
                                                      "dem der Stein gerutscht ist."))
    if befund:
        b += [("h2", "In diesen Messungen")] + befund
    return b


def schluss_gesamt(g):
    b = [("h1", "Warum die Messungen nicht übereinstimmen"),
         ("p", "Die Umkehrzeit eines Wurfs hängt an vier Dingen, die sich von Wurf zu Wurf ändern, und an zwei, die das "
               "Modell nicht kennt:")]
    b += [("b", "Drehrate $n_i$: $\\Delta t_r \\propto 1/|n_i|$. Das ist der größte Effekt. Deshalb immer $|n_i|\\,\\Delta t_r$ "
                "oder $|K_\\mathrm{eff}|$ vergleichen."),
          ("b", "Anfangsschwingung 1 − p: Je ruhiger der Stein losgelassen wird, desto länger dauert die Umkehr, "
                "logarithmisch." + (f" In diesen Messungen liegt 1 − p zwischen {zahl(g['p_min'], '.3f')} und "
                                    f"{zahl(g['p_max'], '.3f')}." if gueltig(g["p_min"], g["p_max"]) else "")),
          ("b", "Größe der Schwingung: Bei schnellem Spin werden die Ausschläge groß, und nach dem Modell sinkt |K|. In "
                "der Simulation ohne Verluste ist das deutlich, in der Messung bleibt die Schwingung wegen der Verluste "
                "kleiner, und der direkte Test von Gl. (41) zeigt kaum eine Abnahme von K."),
          ("b", "Verluste: Reibung am Auflagepunkt und Dämpfung der Schwingung. Pro Umdrehung geht ungefähr derselbe "
                "Anteil der Energie verloren. Die Schwingung bekommt deshalb nur einen Teil der Energie, und die Umkehr "
                "dauert etwa doppelt so lang wie nach Gl. (46′). Ganz langsame Würfe mit wenig Anfangsschwingung kehren "
                "gar nicht um."),
          ("b", "Nicht im Modell: Verluste und Rutschen. Die Simulation ist deshalb immer etwas schneller als die Messung."),
          ("b", "Messfehler: $t_0$ ist wegen der Hand auf etwa ±0,1 s bestimmt; Eingriffe von außen machen eine Messung "
                "unbrauchbar (rote Prüfung).")]
    if g["gestoert"]:
        b.append(("h2", "Gestörte Messungen"))
        for name, text in g["gestoert"]:
            b.append(("a", "fehler", name, text))
    b += [("h2", "Was für die nächsten Messungen hilft"),
          ("b", "Pro Bedingung mehrere Würfe mit ähnlichem $n_i$ machen und $|n_i|\\,\\Delta t_r$ mitteln."),
          ("b", "Gleichmäßig loslassen, ohne Kippen oder Rollen von der Hand, damit 1 − p ähnlich bleibt; oder "
                "absichtlich verschiedene Anfangsschwingungen geben und die Abhängigkeit von 1 − p prüfen."),
          ("b", "Messen, bis der Stein ruht, und nicht vorher anfassen."),
          ("b", "Immer auf derselben, sauberen Unterlage messen. Die Haftreibung μ einmal messen (Neigung, bei der der Stein "
                "rutscht) und in auswerten_v2.py eintragen."),
          ("b", "Für den Schwerpunkt: kleine Rollschwingungen ohne Spin anstoßen und die Rollfrequenz mit dem Modell "
                "vergleichen, sie reagiert stark auf die Schwerpunkthöhe.")]
    return b
