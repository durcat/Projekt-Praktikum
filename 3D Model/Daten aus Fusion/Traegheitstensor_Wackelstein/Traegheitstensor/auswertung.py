"""Traegheitstensor des Wackelsteins fuer h_Stahl = 10 ... 20 mm.

Liest die von Fusion exportierten Rohdaten (fusion_rohdaten.json), verschiebt den
Traegheitstensor mit dem Satz von Steiner vom Ursprung in den Schwerpunkt,
diagonalisiert ihn (Hauptachsentransformation) und vergleicht mit den
Hauptmomenten, die Fusion selbst ausgibt.

Aufruf:  python3 auswertung.py
Ausgabe: ergebnisse.csv, ergebnisse_tabellen.md
"""

import csv
import json
import math
from pathlib import Path

import numpy as np

HIER = Path(__file__).resolve().parent
KGCM2_TO_GCM2 = 1000.0  # 1 kg*cm^2 = 1000 g*cm^2


def tensor_aus_fusion(d):
    """Fusion liefert xx, yy, zz und die Nebenelemente als Tensoreintraege (-int xy dm)."""
    return np.array([
        [d["xx"], d["xy"], d["xz"]],
        [d["xy"], d["yy"], d["yz"]],
        [d["xz"], d["yz"], d["zz"]],
    ])


def steiner_in_schwerpunkt(J_O, m, r):
    """J_S = J_O - m (|r|^2 E - r r^T)."""
    r = np.asarray(r)
    return J_O - m * (r @ r * np.eye(3) - np.outer(r, r))


def hauptachsen(J):
    """Eigenwerte aufsteigend, Eigenvektoren als Spalten, rechtshaendig und mit e3 ~ +z, e1_x > 0."""
    lam, V = np.linalg.eigh(J)
    if V[2, 2] < 0:
        V[:, 2] *= -1
    if V[0, 0] < 0:
        V[:, 0] *= -1
    V[:, 1] = np.cross(V[:, 2], V[:, 0])
    return lam, V


def geschlossene_form_xy(J):
    """Gilt fuer J_xz = J_yz = 0: 2x2-Block in der xy-Ebene."""
    jxx, jyy, jxy = J[0, 0], J[1, 1], J[0, 1]
    mitte = 0.5 * (jxx + jyy)
    radius = math.sqrt((0.5 * (jxx - jyy)) ** 2 + jxy ** 2)
    # 0.5*atan2(2c, a-b) ist der Winkel der Achse zum GROESSEREN Eigenwert;
    # die Achse zum kleineren Eigenwert (e1) steht senkrecht dazu.
    phi_max = 0.5 * math.atan2(2 * jxy, jxx - jyy)
    phi_min = phi_max - math.pi / 2
    if phi_min <= -math.pi / 2:
        phi_min += math.pi
    return mitte - radius, mitte + radius, phi_min


def main():
    roh = json.loads((HIER / "fusion_rohdaten.json").read_text())
    zeilen = []
    for d in roh["data"]:
        h = d["h_Stahl_mm"]
        m = d["m_kg"]
        r = np.array(d["com_cm"])
        J_O = tensor_aus_fusion(d["I_origin_kgcm2"])
        J_S = steiner_in_schwerpunkt(J_O, m, r)
        lam, V = hauptachsen(J_S)
        l1_cf, l2_cf, phi_cf = geschlossene_form_xy(J_S)
        phi_eig = math.atan2(V[1, 0], V[0, 0])
        fusion = np.sort(np.array(d["fusion_principal_kgcm2"]))
        rel = np.max(np.abs(lam - fusion) / fusion)

        # Kontrolle: V^T J V muss diagonal sein
        D = V.T @ J_S @ V
        rest = np.max(np.abs(D - np.diag(np.diag(D)))) / np.max(np.abs(lam))

        zeilen.append(dict(
            h=h, m_g=m * 1000, xs_mm=r[0] * 10, ys_mm=r[1] * 10, zs_mm=r[2] * 10,
            Jxx=J_S[0, 0], Jyy=J_S[1, 1], Jzz=J_S[2, 2],
            Jxy=J_S[0, 1], Jxz=J_S[0, 2], Jyz=J_S[1, 2],
            I1=lam[0], I2=lam[1], I3=lam[2],
            I1_cf=l1_cf, I2_cf=l2_cf, I3_cf=J_S[2, 2],
            phi_deg=math.degrees(phi_eig), phi_cf_deg=math.degrees(phi_cf),
            e1=V[:, 0], e2=V[:, 1], e3=V[:, 2],
            fusion=fusion, rel_fusion=rel, nichtdiag=rest,
        ))

    # ---------- CSV (SI-nahe Einheiten: g, mm, g*cm^2) ----------
    with open(HIER / "ergebnisse.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["h_Stahl_mm", "m_g", "x_S_mm", "y_S_mm", "z_S_mm",
                    "J_xx_gcm2", "J_yy_gcm2", "J_zz_gcm2", "J_xy_gcm2", "J_xz_gcm2", "J_yz_gcm2",
                    "I1_gcm2", "I2_gcm2", "I3_gcm2", "phi_deg",
                    "e1_x", "e1_y", "e1_z", "e2_x", "e2_y", "e2_z", "e3_x", "e3_y", "e3_z",
                    "I1_fusion_gcm2", "I2_fusion_gcm2", "I3_fusion_gcm2", "max_rel_abw_fusion"])
        for z in zeilen:
            k = KGCM2_TO_GCM2
            w.writerow([z["h"], f"{z['m_g']:.4f}", f"{z['xs_mm']:.6f}", f"{z['ys_mm']:.6f}", f"{z['zs_mm']:.4f}",
                        *(f"{z[n] * k:.4f}" for n in ("Jxx", "Jyy", "Jzz", "Jxy", "Jxz", "Jyz")),
                        *(f"{z[n] * k:.4f}" for n in ("I1", "I2", "I3")), f"{z['phi_deg']:.4f}",
                        *(f"{v:.6f}" for v in (*z["e1"], *z["e2"], *z["e3"])),
                        *(f"{v * k:.4f}" for v in z["fusion"]), f"{z['rel_fusion']:.2e}"])

    # ---------- Markdown-Tabellen ----------
    k = KGCM2_TO_GCM2
    md = []
    md.append("### Tabelle 1 – Masse, Schwerpunkt und Trägheitstensor im Schwerpunkt\n")
    md.append("Tensorelemente in g·cm², Schwerpunkt in mm (Ursprung = Mitte der flachen Oberseite).\n")
    md.append("| $h_\\text{Stahl}$ / mm | $m$ / g | $z_S$ / mm | $J_{xx}$ | $J_{yy}$ | $J_{zz}$ | $J_{xy}$ | $J_{xz}$ | $J_{yz}$ |")
    md.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for z in zeilen:
        md.append(f"| {z['h']} | {z['m_g']:.3f} | {z['zs_mm']:.3f} | {z['Jxx']*k:.3f} | {z['Jyy']*k:.3f} | "
                  f"{z['Jzz']*k:.3f} | {z['Jxy']*k:.3f} | {z['Jxz']*k:.1e} | {z['Jyz']*k:.1e} |")
    md.append("")
    md.append("### Tabelle 2 – Hauptträgheitsmomente und Hauptachsen\n")
    md.append("$I_1 \\le I_2 \\le I_3$ in g·cm²; $\\varphi$ = Drehwinkel der Hauptachse $\\vec e_1$ gegen die $x$-Achse um $z$; "
              "Abweichung = größte relative Abweichung zu den von Fusion selbst berechneten Hauptmomenten.\n")
    md.append("| $h_\\text{Stahl}$ / mm | $I_1$ | $I_2$ | $I_3$ | $\\varphi$ / ° | $\\vec e_1$ | $\\vec e_2$ | $\\vec e_3$ | Abw. zu Fusion |")
    md.append("|---:|---:|---:|---:|---:|:--|:--|:--|---:|")
    fmt = lambda v: "(" + ", ".join(f"{c:+.4f}" for c in v) + ")"
    for z in zeilen:
        md.append(f"| {z['h']} | {z['I1']*k:.3f} | {z['I2']*k:.3f} | {z['I3']*k:.3f} | {z['phi_deg']:.3f} | "
                  f"{fmt(z['e1'])} | {fmt(z['e2'])} | {fmt(z['e3'])} | {z['rel_fusion']:.1e} |")
    md.append("")
    (HIER / "ergebnisse_tabellen.md").write_text("\n".join(md))

    # ---------- Konsolen-Ausgabe zur Kontrolle ----------
    z0 = zeilen[0]
    print("Beispiel h=10 mm (kg*cm^2):")
    print(" J_S =\n", np.array([[z0['Jxx'], z0['Jxy'], z0['Jxz']], [z0['Jxy'], z0['Jyy'], z0['Jyz']], [z0['Jxz'], z0['Jyz'], z0['Jzz']]]))
    print(" geschlossene Form:", z0["I1_cf"], z0["I2_cf"], z0["I3_cf"], "phi", z0["phi_cf_deg"])
    print(" numpy eigh       :", z0["I1"], z0["I2"], z0["I3"], "phi", z0["phi_deg"])
    for z in zeilen:
        print(f"h={z['h']:2d}  max|Abw. Fusion|={z['rel_fusion']:.1e}  "
              f"|cf-eig|={max(abs(z['I1']-z['I1_cf']), abs(z['I2']-z['I2_cf']), abs(z['I3']-z['I3_cf'])):.1e}  "
              f"dphi={abs(z['phi_deg']-z['phi_cf_deg']):.1e}  nichtdiag={z['nichtdiag']:.1e}")


if __name__ == "__main__":
    main()
