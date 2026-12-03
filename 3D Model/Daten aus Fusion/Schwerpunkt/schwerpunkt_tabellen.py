"""Schwerpunkt des Wackelsteins für h_Stahl = 10 ... 20 mm.

Liest die aus Fusion exportierten Werte (fusion_schwerpunkt_roh.json) und schreibt
daraus schwerpunkt.csv, schwerpunkt.md und schwerpunkt.tex.
Zur Kontrolle wird der Gesamtschwerpunkt noch einmal selbst aus den
Einzelkörpern berechnet und mit dem Wert von Fusion verglichen.

Aufruf:  python3 schwerpunkt_tabellen.py   (danach: pdflatex schwerpunkt.tex)
"""

import csv
import json
from pathlib import Path

ORDNER = Path(__file__).resolve().parent

# Reihenfolge der Körper in den Tabellen
KOERPER = ["Wackelstein", "Cylinder 1", "Cylinder 2", "Sensor+Akku"]


def komma(wert, stellen=3):
    """Zahl mit Dezimalkomma, ohne '-0,000'."""
    text = f"{wert:.{stellen}f}"
    if float(text) == 0:
        text = text.lstrip("-")
    return text.replace(".", ",")


def schwerpunkt_aus_koerpern(koerper):
    """Gesamtschwerpunkt als massengewichtetes Mittel der Einzelschwerpunkte."""
    m_ges = sum(k["m_g"] for k in koerper.values())
    r = [sum(k["m_g"] * k["com_mm"][i] for k in koerper.values()) / m_ges for i in range(3)]
    return m_ges, r


def main():
    roh = json.loads((ORDNER / "fusion_schwerpunkt_roh.json").read_text())
    zeilen = []
    for d in roh["data"]:
        h = d["h_Stahl_mm"]
        x, y, z = d["com_mm"]
        z_unten = d["z_unten_mm"]

        # Eigene Kontrollrechnung aus den vier Einzelkörpern
        m_selbst, r_selbst = schwerpunkt_aus_koerpern(d["bodies"])
        abweichung = max(abs(r_selbst[i] - d["com_mm"][i]) for i in range(3))

        # Ein Zylinder reicht vom Bohrungsboden (z = -10 mm) bis h - 10 mm,
        # sein Schwerpunkt muss also bei h/2 - 10 mm liegen.
        z_zyl = d["bodies"]["Cylinder 1"]["com_mm"][2]
        zyl_ok = abs(z_zyl - (h / 2 - 10)) < 1e-6

        zeilen.append(dict(
            h=h, m=d["m_g"], x=x, y=y, z=z,
            h_auflage=z - z_unten,      # Höhe über dem tiefsten Punkt (Auflagepunkt)
            unter_oberseite=-z,         # Abstand unter der flachen Oberseite
            z_unten=z_unten, z_oben=d["z_oben_mm"],
            koerper=d["bodies"], abweichung=abweichung, m_selbst=m_selbst, zyl_ok=zyl_ok,
        ))

    # CSV mit allen Werten
    with open(ORDNER / "schwerpunkt.csv", "w", newline="") as f:
        w = csv.writer(f)
        kopf = ["h_Stahl_mm", "m_gesamt_g", "x_S_mm", "y_S_mm", "z_S_mm",
                "hoehe_ueber_auflagepunkt_mm", "abstand_unter_oberseite_mm"]
        for name in KOERPER:
            kurz = name.replace(" ", "_").replace("+", "_")
            kopf += [f"{kurz}_m_g", f"{kurz}_x_mm", f"{kurz}_y_mm", f"{kurz}_z_mm"]
        w.writerow(kopf)
        for zl in zeilen:
            reihe = [zl["h"], f"{zl['m']:.4f}", f"{zl['x']:.6f}", f"{zl['y']:.6f}", f"{zl['z']:.5f}",
                     f"{zl['h_auflage']:.5f}", f"{zl['unter_oberseite']:.5f}"]
            for name in KOERPER:
                k = zl["koerper"][name]
                reihe += [f"{k['m_g']:.4f}"] + [f"{v:.5f}" for v in k["com_mm"]]
            w.writerow(reihe)

    # Markdown
    md = [
        "# Schwerpunkt des Wackelsteins für h_Stahl = 10 … 20 mm",
        "",
        "Aus dem Fusion-Modell `wackelstein_v6` ausgelesen (Genauigkeit `VeryHighCalculationAccuracy`).",
        "Gesamtkörper: Wackelstein (PLA) + zwei Stahlzylinder + Sensor+Akku.",
        "",
        "Koordinaten: Ursprung in der Mitte der flachen Oberseite, x entlang der Kielachse, z nach oben.",
        "Der tiefste Punkt des Steins (Auflagepunkt) liegt bei (0; 0; −19,5) mm.",
        "Die Zylinder stecken 10 mm tief in der Bohrung und ragen um h_Stahl − 10 mm über die Oberseite hinaus.",
        "",
        "## Gesamtschwerpunkt",
        "",
        "| h_Stahl / mm | m / g | x_S / mm | y_S / mm | z_S / mm | Höhe über Auflagepunkt / mm | Abstand unter Oberseite / mm |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for zl in zeilen:
        md.append(f"| {zl['h']} | {komma(zl['m'])} | {komma(zl['x'], 4)} | {komma(zl['y'], 4)} | "
                  f"{komma(zl['z'])} | {komma(zl['h_auflage'])} | {komma(zl['unter_oberseite'])} |")
    md += [
        "",
        "x_S und y_S sind praktisch null: Der Körper ist bei einer Drehung um 180° um die z-Achse symmetrisch.",
        "Der Rest von etwa 0,0001 mm ist Rechenungenauigkeit in Fusion.",
        "",
        "## Schwerpunkte der einzelnen Körper (z in mm)",
        "",
        "| h_Stahl / mm | Wackelstein | Cylinder 1 | Cylinder 2 | Sensor+Akku | m Zylinder / g |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for zl in zeilen:
        k = zl["koerper"]
        md.append(f"| {zl['h']} | {komma(k['Wackelstein']['com_mm'][2])} | {komma(k['Cylinder 1']['com_mm'][2])} | "
                  f"{komma(k['Cylinder 2']['com_mm'][2])} | {komma(k['Sensor+Akku']['com_mm'][2])} | "
                  f"{komma(k['Cylinder 1']['m_g'])} |")
    md += [
        "",
        "x und y der Einzelkörper ändern sich nicht: Wackelstein und Sensor+Akku liegen bei (0; 0),",
        "Cylinder 1 bei (44; −6) mm und Cylinder 2 bei (−44; 6) mm.",
        "",
        "## Kontrolle",
        "",
        "- Gesamtschwerpunkt selbst aus den Einzelkörpern berechnet (Σ mᵢ·rᵢ / Σ mᵢ): "
        f"größte Abweichung zu Fusion {max(zl['abweichung'] for zl in zeilen):.1e} mm.",
        "- Zylinderschwerpunkt liegt bei allen Höhen genau bei z = h_Stahl/2 − 10 mm: "
        + ("ja." if all(zl["zyl_ok"] for zl in zeilen) else "NEIN, bitte prüfen!"),
        "",
    ]
    (ORDNER / "schwerpunkt.md").write_text("\n".join(md))

    # LaTeX für das PDF
    tex = [r"""\documentclass[11pt,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[ngerman]{babel}
\usepackage{lmodern}
\usepackage{amsmath}
\usepackage{icomma}
\usepackage{booktabs}
\usepackage[a4paper,margin=2.2cm]{geometry}
\setlength{\parindent}{0pt}
\setlength{\parskip}{4pt}
\title{Schwerpunkt des Wackelsteins\\[2pt]\large für $h_\text{Stahl} = 10 \dots 20$\,mm}
\date{}
\begin{document}
\maketitle
\vspace{-1.5em}
Aus dem Fusion-Modell \texttt{wackelstein\_v6} ausgelesen. Gesamtkörper aus Wackelstein (PLA),
zwei Stahlzylindern und Sensor+Akku. Ursprung in der Mitte der flachen Oberseite, $x$ entlang
der Kielachse, $z$ nach oben. Der tiefste Punkt (Auflagepunkt) liegt bei $(0;\,0;\,-19{,}5)$\,mm.
Die Zylinder stecken 10\,mm tief in der Bohrung und ragen um $h_\text{Stahl}-10$\,mm über die Oberseite hinaus.

\[
\vec r_S = \frac{\sum_i m_i\,\vec r_{S,i}}{\sum_i m_i},
\qquad
h_\text{Auflage} = z_S - z_\text{unten} = z_S + 19{,}5\,\text{mm}
\]

\section*{Gesamtschwerpunkt}
\begin{center}\begin{tabular}{rrrrrrr}\toprule
$h_\text{Stahl}$ / mm & $m$ / g & $x_S$ / mm & $y_S$ / mm & $z_S$ / mm & $h_\text{Auflage}$ / mm & $-z_S$ / mm \\ \midrule"""]
    for zl in zeilen:
        tex.append(f"${zl['h']}$ & ${komma(zl['m'])}$ & ${komma(zl['x'], 4)}$ & ${komma(zl['y'], 4)}$ & "
                   f"${komma(zl['z'])}$ & ${komma(zl['h_auflage'])}$ & ${komma(zl['unter_oberseite'])}$ \\\\")
    tex.append(r"""\bottomrule\end{tabular}\end{center}
$h_\text{Auflage}$: Höhe des Schwerpunkts über dem Auflagepunkt. $-z_S$: Abstand unter der flachen Oberseite.
$x_S$ und $y_S$ sind wegen der $180^\circ$-Symmetrie um $z$ praktisch null (Rest aus der Rechnung in Fusion).

\section*{Schwerpunkte der einzelnen Körper ($z$ in mm)}
\begin{center}\begin{tabular}{rrrrrr}\toprule
$h_\text{Stahl}$ / mm & Wackelstein & Zylinder 1 & Zylinder 2 & Sensor+Akku & $m_\text{Zylinder}$ / g \\ \midrule""")
    for zl in zeilen:
        k = zl["koerper"]
        tex.append(f"${zl['h']}$ & ${komma(k['Wackelstein']['com_mm'][2])}$ & ${komma(k['Cylinder 1']['com_mm'][2])}$ & "
                   f"${komma(k['Cylinder 2']['com_mm'][2])}$ & ${komma(k['Sensor+Akku']['com_mm'][2])}$ & "
                   f"${komma(k['Cylinder 1']['m_g'])}$ \\\\")
    tex.append(r"""\bottomrule\end{tabular}\end{center}
$x$ und $y$ der Einzelkörper bleiben gleich: Wackelstein und Sensor+Akku bei $(0;\,0)$,
Zylinder 1 bei $(44;\,-6)$\,mm, Zylinder 2 bei $(-44;\,6)$\,mm.
\end{document}""")
    (ORDNER / "schwerpunkt.tex").write_text("\n".join(tex))

    # Kurze Ausgabe zur Kontrolle
    for zl in zeilen:
        print(f"h={zl['h']:2d}  z_S={zl['z']:.4f} mm  Auflage={zl['h_auflage']:.4f} mm  "
              f"Abw.={zl['abweichung']:.1e} mm  m-Diff={abs(zl['m_selbst'] - zl['m']):.1e} g  Zylinder ok={zl['zyl_ok']}")


if __name__ == "__main__":
    main()
