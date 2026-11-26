"""Erzeugt tensoren.tex (und mit pdflatex tensoren.pdf) mit allen Traegheitstensoren in Matrixform.

Aufruf:  python3 tensoren_pdf.py && pdflatex tensoren.tex
"""

import json
import math
from pathlib import Path

import numpy as np

HIER = Path(__file__).resolve().parent


def z(v, n=3):
    """Zahl mit Dezimalkomma (icomma) und ohne '-0,000'."""
    s = f"{v:.{n}f}"
    if float(s) == 0:
        s = s.lstrip("-")
    return s.replace(".", ",")


def matrix(M, n=3):
    zeilen = [" & ".join(z(v, n) for v in row) for row in M]
    return "\\begin{pmatrix}" + " \\\\ ".join(zeilen) + "\\end{pmatrix}"


def daten():
    out = []
    for d in json.loads((HIER / "fusion_rohdaten.json").read_text())["data"]:
        m = d["m_kg"]
        r = np.array(d["com_cm"])
        I = d["I_origin_kgcm2"]
        J_O = np.array([[I["xx"], I["xy"], I["xz"]],
                        [I["xy"], I["yy"], I["yz"]],
                        [I["xz"], I["yz"], I["zz"]]]) * 1000  # g cm^2
        S = m * 1000 * (r @ r * np.eye(3) - np.outer(r, r))
        J_S = J_O - S
        # Symmetrie: J_xz = J_yz = 0 (numerischer Rest < 1e-3 g cm^2)
        J_sym = J_S.copy()
        J_sym[0, 2] = J_sym[2, 0] = J_sym[1, 2] = J_sym[2, 1] = 0.0
        lam, V = np.linalg.eigh(J_sym)
        if V[2, 2] < 0:
            V[:, 2] *= -1
        if V[0, 0] < 0:
            V[:, 0] *= -1
        V[:, 1] = np.cross(V[:, 2], V[:, 0])
        t = 2 * J_sym[0, 1] / (J_sym[0, 0] - J_sym[1, 1])
        phi = 0.5 * math.atan(t)
        out.append(dict(h=d["h_Stahl_mm"], m=m * 1000, r=r * 10, J_O=J_O, S=S, J_S=J_S, J=J_sym,
                        lam=lam, Q=V, t=t, phi=phi, rest=max(abs(J_S[0, 2]), abs(J_S[1, 2]))))
    return out


def dms(grad):
    x = abs(grad)
    d = int(x)
    mm = (x - d) * 60
    m = int(mm)
    s = round((mm - m) * 60)
    if s == 60:
        s, m = 0, m + 1
    return f"{d}^\\circ\\,{m:02d}'\\,{s:02d}''"


def main():
    D = daten()
    L = []
    L.append(r"""\documentclass[11pt,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[ngerman]{babel}
\usepackage{lmodern}
\usepackage{amsmath,amssymb}
\usepackage{icomma}
\usepackage{booktabs}
\usepackage[a4paper,margin=2.2cm]{geometry}
\usepackage{needspace}
\setlength{\parindent}{0pt}
\setlength{\parskip}{4pt}
\allowdisplaybreaks
\title{Trägheitstensoren des Wackelsteins\\[2pt]\large für $h_\text{Stahl} = 10 \dots 20$\,mm}
\date{}
\begin{document}
\maketitle
\vspace{-1.5em}
""")
    L.append(r"""\section*{Grundlagen}
Gesamtkörper aus Wackelstein (PLA, $1{,}24$\,g/cm$^3$), zwei Stahlzylindern ($d = 10$\,mm,
$8{,}0$\,g/cm$^3$, bei $(\pm 44, \mp 6)$\,mm) und Sensor+Akku ($8{,}38$\,g). Die Zylinder stecken
10\,mm tief in der Bohrung und ragen um $h_\text{Stahl}-10$\,mm über die Oberseite hinaus.
Ursprung in der Mitte der flachen Oberseite, $x$ entlang der Kielachse, $z$ nach oben.
Alle Tensorelemente in g\,cm$^2$ ($1$\,g\,cm$^2 = 10^{-7}$\,kg\,m$^2$), Längen in mm.

\begin{align*}
J_{ij} &= \int \left(r^2\delta_{ij} - x_i x_j\right)\mathrm dm
&&\text{(Nebenelemente } J_{xy} = -\textstyle\int xy\,\mathrm dm\text{)}\\
\mathbf J^{(S)} &= \mathbf J^{(O)} - m\left(|\vec r_S|^2\,\mathbf E - \vec r_S\,\vec r_S^{\,T}\right)
&&\text{(Steiner)}\\
\mathbf Q^T\,\mathbf J^{(S)}\,\mathbf Q &= \operatorname{diag}(I_1, I_2, I_3),
\quad \mathbf Q = (\vec e_1\;\vec e_2\;\vec e_3)
&&\text{(Hauptachsentransformation)}\\
I_{1,2} &= \frac{J_{xx}+J_{yy}}{2} \mp \sqrt{\Big(\frac{J_{xx}-J_{yy}}{2}\Big)^2 + J_{xy}^2},
\quad I_3 = J_{zz} &&\\
\tan 2\varphi &= \frac{2J_{xy}}{J_{xx}-J_{yy}},
\quad \mathbf Q = \begin{pmatrix}\cos\varphi & -\sin\varphi & 0\\ \sin\varphi & \cos\varphi & 0\\ 0&0&1\end{pmatrix}
&&\text{(Kielwinkel } \varphi\text{)}
\end{align*}

$\mathbf J^{(O)}$ ist der von Fusion gelieferte Tensor bezogen auf den Ursprung (ungerundet übernommen).
Wegen der $180^\circ$-Symmetrie um $z$ gilt exakt $J_{xz} = J_{yz} = 0$. Fusion liefert dort numerische
Reste unter $10^{-3}$\,g\,cm$^2$; diese sind in $\mathbf J^{(S)}$ auf null gesetzt. Ein negativer Kielwinkel
bedeutet: Von oben ($+z$) gesehen ist $\vec e_1$ im Uhrzeigersinn gegen die Kielachse gedreht.
""")

    L.append(r"\section*{Übersicht}")
    L.append(r"\begin{center}\small\begin{tabular}{rrrrrrrr}\toprule")
    L.append(r"$h$ / mm & $m$ / g & $z_S$ / mm & $I_1$ & $I_2$ & $I_3$ & $\varphi$ / $^\circ$ & $|\varphi|$ \\ \midrule")
    for d in D:
        L.append(f"${d['h']}$ & ${z(d['m'])}$ & ${z(d['r'][2])}$ & ${z(d['lam'][0])}$ & ${z(d['lam'][1])}$ & "
                 f"${z(d['lam'][2])}$ & ${z(math.degrees(d['phi']), 4)}$ & ${dms(math.degrees(d['phi']))}$ \\\\")
    L.append(r"\bottomrule\end{tabular}\end{center}")
    L.append(r"\newpage")

    for d in D:
        L.append(r"\needspace{18\baselineskip}")
        L.append(f"\\section*{{$h_\\text{{Stahl}} = {d['h']}$\\,mm}}")
        L.append(f"$m = {z(d['m'])}$\\,g, \\quad $\\vec r_S = ({z(d['r'][0], 4)};\\ {z(d['r'][1], 4)};\\ {z(d['r'][2], 3)})$\\,mm")
        L.append(r"\begin{align*}")
        L.append(f"\\mathbf J^{{(O)}} &= {matrix(d['J_O'])}"
                 f"&\\mathbf J^{{(S)}} &= {matrix(d['J'])} \\\\[6pt]")
        L.append(f"\\mathbf Q &= {matrix(d['Q'], 5)}"
                 f"&\\mathbf Q^T\\mathbf J^{{(S)}}\\mathbf Q &= {matrix(np.diag(d['lam']))}")
        L.append(r"\end{align*}")
        L.append("Kielwinkel:")
        L.append(f"\\[\\tan 2\\varphi = \\frac{{2\\cdot {z(d['J'][0,1])}}}{{{z(d['J'][0,0])} - {z(d['J'][1,1])}}}"
                 f" = {z(d['t'], 6)}"
                 f"\\quad\\Rightarrow\\quad"
                 f"\\varphi = {z(math.degrees(d['phi']), 4)}^\\circ = {z(d['phi'], 6)}\\,\\text{{rad}}"
                 f" = -{dms(math.degrees(d['phi']))}\\]")
        L.append("")
    L.append(r"\end{document}")
    (HIER / "tensoren.tex").write_text("\n".join(L))
    print("tensoren.tex geschrieben")


if __name__ == "__main__":
    main()
