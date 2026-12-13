"""Die PDF-Berichte der Auswertung, Version 3 (Stand 10.12.2026).

bericht.py bleibt unverändert und wird hier benutzt. Neu ist nur, was die Schwerpunkt-Korrektur
betrifft (schwerpunkt_korrektur.py, Schalter SCHWERPUNKT_KORREKTUR in auswerten_v3.py):

  * pruefungen: dazu eine Prüfung, ob die Korrektur zur Rollbedingung passt,
  * text_bild: Text zu Bild 9 und ein Hinweis bei Bild 1, wenn korrigiert wurde,
  * messbericht, gesamtbericht: wie in bericht.py, aber im Kasten oben und in der Fußzeile
    steht, ob mit oder ohne Schwerpunkt-Korrektur gerechnet wurde,
  * text_gesamt_hebelarm: Text zum Hebelarm aus allen Messungen im Gesamtbericht.
"""
from datetime import datetime

import numpy as np

import bericht
from bericht import FARBE, RANG, Bericht, gueltig, prozent, zahl, zusammenzaehlen


def mm(r, format=".1f"):
    """Hebelarm als (x | y | z) mm, '–' wenn es ihn nicht gibt."""
    if r is None:
        return "–"
    return "(" + " | ".join(zahl(x, format) for x in r) + ") mm"


def korrektur_kurz(k):
    """Eine Zeile für den Kasten oben im Bericht."""
    if not k["sk_an"]:
        return "aus: Beschleunigung wie gemessen, am Ort des Sensors (wie Version 2)"
    text = f"an: Hebelarm r = {mm(k['r_mm'])}, {k['r_quelle']}"
    if gueltig(k["rest_ohne"], k["rest_mit"]):
        text += (f" · Abweichung von der Rollbedingung {zahl(k['rest_ohne'], '.2f')} → "
                 f"{zahl(k['rest_mit'], '.2f', 'm/s²')}")
    return text


# Prüfungen

def pruefungen(k):
    """Alle Prüfungen aus bericht.py und dazu die zur Schwerpunkt-Korrektur (Bild 9)."""
    p = bericht.pruefungen(k)
    if not k["sk_an"]:
        return p
    if gueltig(k["rest_ohne"], k["rest_mit"]):
        besser = k["rest_mit"] < k["rest_ohne"]
        text = (f"Abweichung der Beschleunigung von der Rollbedingung {'sinkt' if besser else 'steigt'} von "
                f"{zahl(k['rest_ohne'], '.2f')} auf {zahl(k['rest_mit'], '.2f', 'm/s²')}")
        if gueltig(k["rest_bester"]):
            text += f" (mit dem aus dieser Messung geschätzten Hebelarm {zahl(k['rest_bester'], '.2f', 'm/s²')})"
        text += "." if besser else ". Der eingestellte Hebelarm HEBELARM_MM passt nicht zu dieser Messung."
        p.append(bericht._a("ok" if besser else "warnung", "Schwerpunkt-Korrektur", text, 9))
    if k["r_schaetz_mm"]:
        abstand = np.abs(np.array(k["r_schaetz_mm"]) - np.array(k["r_mm"]))
        achse = "xyz"[int(np.argmax(abstand))]
        if abstand.max() > 2:
            p.append(bericht._a("info", "Hebelarm geschätzt",
                                f"aus dieser Messung {mm(k['r_schaetz_mm'])} ± {mm(k['r_schaetz_fehler_mm'])}, "
                                f"in {achse} {zahl(abstand.max(), '.1f', 'mm')} anders als eingestellt "
                                f"{mm(k['r_mm'])}. Einzelne Messungen streuen, der Mittelwert steht im Gesamtbericht.",
                                9))
    return p


# Texte zu den Bildern

def text_bild(nr, k, pr):
    """Wie bericht.text_bild, dazu Bild 9 und bei Bild 1 ein Hinweis auf die Korrektur."""
    if nr != 9:
        bloecke = bericht.text_bild(nr, k, pr)
        if nr == 1 and k["sk_an"]:
            bloecke += [("a", "info", "Schwerpunkt-Korrektur an",
                         f"(b) zeigt die Beschleunigung im Schwerpunkt, grau dahinter die Werte am Sensor. "
                         f"Größter Betrag einer Achse am Sensor {zahl(k['a_max_sensor'], '.1f', 'm/s²')}, "
                         f"im Schwerpunkt {zahl(k['a_max'], '.1f', 'm/s²')}. Mehr dazu in Bild 9.")]
        return bloecke
    zeigt, erwartet, abweichung, befund = _text_schwerpunkt(k)
    bloecke = [("h2", "Was das Bild zeigt")] + [("p", x) for x in zeigt]
    bloecke += [("h2", "Was man physikalisch erwartet")] + [("p", x) for x in erwartet]
    bloecke += [("h2", "Was es bedeutet, wenn die Messung davon abweicht")] + [("b", x) for x in abweichung]
    befunde = befund + bericht._befunde(pr, nr)
    if befunde:
        bloecke += [("h2", "In dieser Messung")] + befunde
    return bloecke


def _text_schwerpunkt(k):
    zeigt = ["(a) bis (c) Die Beschleunigung ohne Schwerkraft ($a - g$) in den drei Achsen des Steins, für die 2 s, "
             "in denen die Korrektur am größten ist. Grau: wie der Sensor sie misst. Farbig: auf den Schwerpunkt "
             "umgerechnet, $a_S = a_P - \\alpha \\times r - \\omega \\times (\\omega \\times r)$ mit dem Hebelarm "
             f"r = {mm(k['r_mm'])} vom Schwerpunkt zum Sensor ({k['r_quelle']}). Schwarz gestrichelt: was die "
             "Rollbedingung (Gl. 6) für den Schwerpunkt vorhersagt, nur aus Drehrate, Lage und Form der Unterseite "
             "gerechnet. (d) Wie groß die beiden Teile der Korrektur über die ganze Bewegung sind, als gleitender "
             "Effektivwert über 0,25 s. (e) Tangential- durch Normalkraft am Auflagepunkt. Die Kraft des Tisches auf "
             "den Stein ist $M$ mal dem, was ein Sensor im Schwerpunkt messen würde ($M a_S = M g + F$). Deshalb lässt "
             "sich die Haftreibung, die der Stein braucht, direkt aus der korrigierten Messung ablesen."]
    erwartet = ["Der Sensor sitzt einige Millimeter neben dem Schwerpunkt. Beim Schaukeln ändert sich die Drehrate "
                "schnell (Winkelbeschleunigung bis über 100 rad/s²), dann misst der Sensor den Tangentialanteil "
                "$\\alpha \\times r$ zusätzlich. Beim Spin um die Hochachse kommt der Zentripetalanteil "
                "$\\omega_z^2 r$ dazu, wenn der Sensor nicht genau auf der Hochachse sitzt. Stimmt r und rollt der "
                "Stein ohne zu gleiten, liegt die farbige Kurve näher an der gestrichelten als die graue. Winkel, Spin, "
                "Energien, Umkehrzeit und K ändern sich durch die Korrektur nicht, weil sie nur aus dem Gyroskop "
                "kommen. Die Beschleunigung wird dort nur in Ruhe gebraucht, und in Ruhe ist die Korrektur null."]
    abweichung = [
        "Farbig liegt weiter von der Rollbedingung weg als grau: Der eingestellte Hebelarm stimmt nicht (Vorzeichen "
        "oder Achse vertauscht?). Mit dem geschätzten Wert aus dieser Messung und aus dem Gesamtbericht vergleichen "
        "(HEBELARM_MM in auswerten_v3.py).",
        "Farbig und gestrichelt unterscheiden sich auch nach der Korrektur deutlich: Der Stein rutscht oder springt "
        "(dann gilt die Rollbedingung nicht), die Form der Unterseite im Modell ist ungenau, oder die Lage ist durch "
        "die Drift des Gyroskops etwas falsch, dann landet ein Teil der Schwerkraft in $x$ und $y$.",
        "Der Tangentialanteil in (d) ist sehr zackig: α entsteht durch Ableiten des Gyroskops, das verstärkt sein "
        "Rauschen. Dann GLAETTUNG_S in schwerpunkt_korrektur.py etwas größer wählen.",
        "In (e) liegt die gemessene Kurve über der roten Linie, die aus der Rollbedingung aber nicht: Der Stein "
        "braucht zeitweise mehr Haftreibung, als angenommen ist, und rutscht vermutlich. μ ist nur angenommen.",
        "Am Sensor und im Schwerpunkt unterscheiden sich in (e) stark: Ohne Korrektur würde man die nötige "
        "Haftreibung falsch ablesen.",
    ]
    befund = []
    if k["r_schaetz_mm"]:
        befund.append(("a", "info", "Hebelarm aus dieser Messung",
                       f"{mm(k['r_schaetz_mm'])} ± {mm(k['r_schaetz_fehler_mm'])} (kleinste Quadrate gegen die "
                       f"Rollbedingung), eingestellt ist {mm(k['r_mm'])}."))
    if gueltig(k["korr_tan_max"], k["korr_zen_max"]):
        befund.append(("a", "info", "Größe der Korrektur",
                       f"Tangentialanteil bis {zahl(k['korr_tan_max'], '.2f', 'm/s²')}, Zentripetalanteil bis "
                       f"{zahl(k['korr_zen_max'], '.2f', 'm/s²')} (Effektivwert über 0,25 s)."))
    if gueltig(k["mu_S_99"], k["mu_roll_99"]):
        status = "warnung" if k["mu_S_99"] > k["mu"] >= k["mu_roll_99"] else "info"
        befund.append(("a", status, "Haftreibung",
                       f"gemessen im Schwerpunkt bis {zahl(k['mu_S_99'], '.2f')}, am Sensor (ohne Korrektur) bis "
                       f"{zahl(k['mu_P_99'], '.2f')}, aus der Rollbedingung bis {zahl(k['mu_roll_99'], '.2f')} "
                       f"(99 % der Zeit), angenommen μ = {zahl(k['mu'], '.1f')}."
                       + (f" Über μ liegt die gemessene Kurve {prozent(k['mu_S_anteil'])} der Zeit."
                          if gueltig(k["mu_S_anteil"]) and k["mu_S_anteil"] > 0 else "")))
    return zeigt, erwartet, abweichung, befund


# Berichte (wie in bericht.py, dazu der Stand der Schwerpunkt-Korrektur)

def messbericht(pfad, k, pr, bilder):
    """Der Bericht zu einer Messung. bilder: Liste (nr, titel, zeichner, hoehe)."""
    datum = k["datum"] or ""
    an_aus = "mit Schwerpunkt-Korrektur" if k["sk_an"] else "ohne Schwerpunkt-Korrektur"
    b = Bericht(pfad, f"Auswertung {k['name']}",
                f"{k['name']} · {an_aus} · erstellt {datetime.now():%d.%m.%Y %H:%M} mit auswerten_v3.py")
    b.pdf.infodict()["Creator"] = "auswerten_v3.py (Wackelstein)"
    b.titel(f"Auswertung {k['name']}",
            f"{(k['person'] or '').capitalize()} · Eisenstab {zahl(k['stab'], 'g', 'mm')}"
            + (f" · gemessen {datum}" if datum else "") + f" · Messrate {zahl(k['rate'], '.1f', 'Hz')}"
            + f" · {zahl(k['dauer'], '.1f', 's')} Daten · {an_aus}")

    zeilen = [("Art der Messung", bericht._art_text(k))]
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
    zeilen.append(("Schwerpunkt-Korrektur", korrektur_kurz(k)))   # neu in Version 3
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
             "Gleichungsnummern beziehen sich auf Garcia & Hubbard, Proc. R. Soc. Lond. A 418, 165–197 (1988). "
             + ("Mit Schwerpunkt-Korrektur gibt es zusätzlich Bild 9." if k["sk_an"] else
                "Gerechnet ohne Schwerpunkt-Korrektur (SCHWERPUNKT_KORREKTUR = False in auswerten_v3.py)."),
             groesse=8.6, farbe=FARBE["grau"])

    for nr, titel, zeichner, hoehe in bilder:
        b.neue_seite()
        b.ueberschrift(f"Bild {nr}: {titel}")
        b.bild(zeichner, hoehe)
        b.bloecke(text_bild(nr, k, pr))

    b.neue_seite()
    b.bloecke(bericht.text_abweichungen(k, pr))
    b.schliessen()


def gesamtbericht(pfad, g, bilder):
    """Der Bericht über alle Messungen. g: die Zahlen aus auswerten_v3.zusammenfassung,
    bilder: Liste (titel, zeichner, hoehe, bausteine)."""
    an_aus = "mit Schwerpunkt-Korrektur" if g.get("sk_an") else "ohne Schwerpunkt-Korrektur"
    b = Bericht(pfad, "Gesamtauswertung Wackelstein",
                f"Gesamtauswertung · {an_aus} · erstellt {datetime.now():%d.%m.%Y %H:%M} mit auswerten_v3.py")
    b.pdf.infodict()["Creator"] = "auswerten_v3.py (Wackelstein)"
    b.titel("Gesamtauswertung aller Messungen",
            f"{g['anzahl']} Messungen: " + ", ".join(f"{n} × {art}" for art, n in g["arten"].items())
            + f" · {an_aus}")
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


def text_gesamt_hebelarm(g):
    """Text zum Bild 'Hebelarm aus allen Messungen' im Gesamtbericht."""
    bloecke = [("h2", "Was das Bild zeigt"),
               ("p", "(a) Der Hebelarm r vom Schwerpunkt zum Sensor, aus jeder Messung einzeln geschätzt: Kleinste "
                     "Quadrate zwischen der gemessenen Beschleunigung und der Rollbedingung, solange der Stein frei rollt "
                     "(schwerpunkt_korrektur.py). Gestrichelt der Wert, mit dem korrigiert wurde. (b) Wie weit die "
                     "Beschleunigung von der Rollbedingung abweicht: am Sensor ohne Korrektur, im Schwerpunkt mit dem "
                     "benutzten Hebelarm und mit dem Hebelarm, den die Messung selbst am besten findet."),
               ("h2", "Was herauskommt")]
    if gueltig(*(g.get("hebelarm_mittel") or [None])):
        streu = g.get("hebelarm_streu")
        bloecke.append(("b", f"Mittel über {g['hebelarm_n']} ungestörte Messungen: r = {mm(g['hebelarm_mittel'])}"
                             + (f", Streuung von Messung zu Messung {mm(streu)}" if streu and gueltig(*streu) else "")
                             + f". Benutzt wurde {mm(g['hebelarm_benutzt'])} ({g['hebelarm_quelle']})."))
    if gueltig(g.get("rest_ohne_median"), g.get("rest_mit_median")):
        bloecke.append(("b", f"Abweichung von der Rollbedingung im Median {zahl(g['rest_ohne_median'], '.2f')} m/s² "
                             f"ohne und {zahl(g['rest_mit_median'], '.2f', 'm/s²')} mit Korrektur. Kleiner wird sie in "
                             f"{g['rest_besser']} von {g['hebelarm_n']} Messungen."))
    bloecke += [("b", "Was übrig bleibt, kommt nicht vom Hebelarm: Rauschen und Vibration auf dem Tisch, kleine Fehler "
                      "der Lage (dann landet etwas Schwerkraft in x und y), die Form der Unterseite im Modell und kurzes "
                      "Rutschen."),
                ("b", "Die Achse, die am stärksten streut, ist am schlechtesten bestimmt. Am sichersten ist es, r einmal "
                      "nachzumessen: Mitte des IMU-Chips auf dem Board, im Körpersystem des Steins, minus Schwerpunkt "
                      "(0; 0; z_S) aus stein.py, und in HEBELARM_MM eintragen."),
                ("klein", "r_z hängt an der Schwerpunkthöhe a des Modells: Geschätzt wird eigentlich die Höhe des Sensors "
                          "über dem Auflagepunkt, a + r_z. Winkel, Spin, Energien und Umkehrzeit hängen nicht von r ab, "
                          "sie kommen nur aus dem Gyroskop.")]
    return bloecke
