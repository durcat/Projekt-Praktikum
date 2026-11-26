# Trägheitstensor des Wackelsteins in Abhängigkeit von $h_\text{Stahl}$

Modell: `wackelstein_v6` (Fusion). Gerechnet wird der **Gesamtkörper** aus vier Teilkörpern:

| Teilkörper | Material | Masse |
|---|---|---|
| Wackelstein (halbes Ellipsoid, $a = 81{,}25$ mm, $b = 19{,}5$ mm) | PLA, 1,24 g/cm³ | 65,797 g |
| Cylinder 1 bei $(x, y) = (+44, -6)$ mm, $d = 10$ mm | Stahl, 8,0 g/cm³ | $6{,}283\,\text{g} \cdot h_\text{Stahl}/10\,\text{mm}$ |
| Cylinder 2 bei $(x, y) = (-44, +6)$ mm, $d = 10$ mm | Stahl, 8,0 g/cm³ | wie Cylinder 1 |
| Sensor+Akku (33 × 20 × 13 mm, in der Tasche) | Ersatzdichte 0,977 g/cm³ | 8,380 g |

Koordinatensystem: Ursprung in der Mitte der flachen Oberseite, $x$ entlang der langen Achse,
$z$ senkrecht zur Oberseite (Ellipsoid liegt bei $z < 0$).

Variiert wird der Fusion-Parameter `h_Stahl` von 10 bis 20 mm in 1-mm-Schritten (das sind **11** Höhen).
`T_Stahl` (Bohrungstiefe) bleibt 10 mm. Die Zylinder stecken also immer 10 mm in der Bohrung und
ragen um $h_\text{Stahl} - 10$ mm über die Oberseite hinaus. Nach den Messungen ist `h_Stahl` wieder auf 10 mm gestellt.

Dateien: `fusion_rohdaten.json` (Rohdaten aus der Fusion-API), `auswertung.py` (Rechnung),
`ergebnisse.csv` (alle Werte maschinenlesbar).

---

## 1 Rechenweg (symbolisch)

### 1.1 Trägheitstensor

$$
J_{ij} = \int \left( r^2 \delta_{ij} - x_i x_j \right) \mathrm{d}m ,
\qquad
\mathbf{J} =
\begin{pmatrix}
J_{xx} & J_{xy} & J_{xz} \\
J_{xy} & J_{yy} & J_{yz} \\
J_{xz} & J_{yz} & J_{zz}
\end{pmatrix}
$$

mit $J_{xx} = \int (y^2 + z^2)\,\mathrm{d}m$ usw. und den Nebenelementen $J_{xy} = -\int xy\,\mathrm{d}m$
(also den negativen Deviationsmomenten). $\mathbf J$ ist reell und symmetrisch.

### 1.2 Verschiebung in den Schwerpunkt (Steiner)

Fusion liefert $\mathbf J^{(O)}$ bezogen auf den Ursprung. Mit der Gesamtmasse $m$ und dem Schwerpunkt
$\vec r_S = (x_S, y_S, z_S)^T$ gilt

$$
\mathbf J^{(S)} = \mathbf J^{(O)} - m \left( |\vec r_S|^2 \, \mathbf E - \vec r_S \, \vec r_S^{\,T} \right) .
$$

### 1.3 Hauptachsentransformation (Diagonalisierung)

Gesucht sind Richtungen $\vec e$, für die der Drehimpuls parallel zur Drehachse ist:

$$
\mathbf J^{(S)} \vec e = I \, \vec e
\quad\Longleftrightarrow\quad
\det\!\left( \mathbf J^{(S)} - I \, \mathbf E \right) = 0 .
$$

Ausgeschrieben ist das die charakteristische Gleichung

$$
I^3 - \operatorname{tr}(\mathbf J)\, I^2
+ \tfrac12\!\left[ \operatorname{tr}(\mathbf J)^2 - \operatorname{tr}(\mathbf J^2) \right] I
- \det \mathbf J = 0 .
$$

Weil $\mathbf J$ symmetrisch ist, hat sie drei reelle Lösungen $I_1 \le I_2 \le I_3$ (die **Hauptträgheitsmomente**),
und die zugehörigen Eigenvektoren $\vec e_1, \vec e_2, \vec e_3$ (die **Hauptträgheitsachsen**) stehen senkrecht
aufeinander. Mit der Drehmatrix $\mathbf Q = (\vec e_1 \;\; \vec e_2 \;\; \vec e_3)$ wird der Tensor diagonal:

$$
\mathbf Q^T \mathbf J^{(S)} \mathbf Q = \operatorname{diag}(I_1, I_2, I_3) .
$$

### 1.4 Vereinfachung durch die Symmetrie des Wackelsteins

Der Körper geht bei einer Drehung um 180° um die $z$-Achse in sich über: Das Ellipsoid und die Tasche sind
zentriert, und die beiden Zylinder liegen punktsymmetrisch bei $(+44, -6)$ und $(-44, +6)$ mm.
Zu jedem Massenelement bei $(x, y, z)$ gibt es also eines bei $(-x, -y, z)$, und damit verschwinden

$$
J_{xz} = -\int xz\,\mathrm{d}m = 0, \qquad J_{yz} = -\int yz\,\mathrm{d}m = 0 .
$$

(Fusion liefert numerisch $|J_{xz}|, |J_{yz}| < 10^{-3}$ g·cm², also etwa $10^{-5}$ von $I_1$.)
Der Tensor zerfällt in einen $2\times2$-Block und $J_{zz}$:

$$
\mathbf J^{(S)} =
\begin{pmatrix}
J_{xx} & J_{xy} & 0 \\
J_{xy} & J_{yy} & 0 \\
0 & 0 & J_{zz}
\end{pmatrix}
\;\Rightarrow\;
I_3 = J_{zz}, \quad \vec e_3 = \vec e_z .
$$

Für den $xy$-Block dreht man um $z$ um den Winkel $\varphi$:
$\vec e_1 = (\cos\varphi, \sin\varphi, 0)^T$, $\vec e_2 = (-\sin\varphi, \cos\varphi, 0)^T$.
Das Nebenelement des gedrehten Tensors lautet

$$
J'_{12} = \tfrac12 (J_{yy} - J_{xx}) \sin 2\varphi + J_{xy} \cos 2\varphi \overset{!}{=} 0
\quad\Rightarrow\quad
\boxed{\tan 2\varphi = \frac{2 J_{xy}}{J_{xx} - J_{yy}}}
$$

Die Diagonalelemente sind dann die Hauptmomente

$$
\boxed{I_{1,2} = \frac{J_{xx} + J_{yy}}{2} \mp \sqrt{\left( \frac{J_{xx} - J_{yy}}{2} \right)^2 + J_{xy}^2}}
\qquad
\boxed{I_3 = J_{zz}}
$$

Von den zwei Lösungen für $\varphi$ (Abstand 90°) gehört der Hauptwert $|\varphi| < 45°$ hier zu $I_1$,
weil $J_{xx} \ll J_{yy}$ ist. $\vec e_1$ ist die lange Achse, um die sich der Stein am leichtesten dreht.

Die beiden Zylinder liegen nicht auf der $x$-Achse, sondern auf einer um $\arctan(-6/44) = -7{,}8°$ geneigten Linie.
Das erzeugt $J_{xy} \neq 0$ und kippt die Hauptachsen um $\varphi$ gegen die Geometrieachsen des Ellipsoids.

---

## 2 Zahlenbeispiel für $h_\text{Stahl} = 10$ mm

Rohdaten aus Fusion (Einheiten g, mm, g·cm²):

$$
m = 86{,}743\ \text{g}, \qquad \vec r_S = (0{,}0001;\ 0{,}0000;\ -7{,}142)\ \text{mm}
$$

$$
\mathbf J^{(O)} =
\begin{pmatrix}
126{,}644 & 27{,}720 & 0{,}001 \\
27{,}720 & 1321{,}914 & 0{,}000 \\
0{,}001 & 0{,}000 & 1323{,}149
\end{pmatrix} \text{g·cm}^2
$$

**Steiner.** Wegen $x_S \approx y_S \approx 0$ ist nur $m z_S^2 = 86{,}743\ \text{g} \cdot (0{,}7142\ \text{cm})^2 = 44{,}249$ g·cm² abzuziehen,
und zwar von $J_{xx}$ und $J_{yy}$. $J_{zz}$ und $J_{xy}$ bleiben gleich:

$$
\mathbf J^{(S)} =
\begin{pmatrix}
82{,}395 & 27{,}720 & 0 \\
27{,}720 & 1277{,}665 & 0 \\
0 & 0 & 1323{,}149
\end{pmatrix} \text{g·cm}^2
$$

**Hauptmomente.**

$$
\frac{J_{xx} + J_{yy}}{2} = 680{,}030, \qquad
\sqrt{\left(\frac{82{,}395 - 1277{,}665}{2}\right)^2 + 27{,}720^2} = \sqrt{597{,}635^2 + 27{,}720^2} = 598{,}278
$$

$$
I_1 = 81{,}752\ \text{g·cm}^2, \qquad I_2 = 1278{,}307\ \text{g·cm}^2, \qquad I_3 = J_{zz} = 1323{,}149\ \text{g·cm}^2
$$

**Hauptachsen.**

$$
\tan 2\varphi = \frac{2 \cdot 27{,}720}{82{,}395 - 1277{,}665} = -0{,}04638
\;\Rightarrow\; 2\varphi = -2{,}656°
\;\Rightarrow\; \varphi = -1{,}328°
$$

$$
\vec e_1 = (0{,}9997;\ -0{,}0232;\ 0), \qquad
\vec e_2 = (0{,}0232;\ 0{,}9997;\ 0), \qquad
\vec e_3 = (0;\ 0;\ 1)
$$

**Probe.** $\mathbf Q^T \mathbf J^{(S)} \mathbf Q$ ist bis auf Rundungsfehler ($\sim 10^{-17}$ relativ) diagonal. Die Werte
stimmen mit den Hauptmomenten, die Fusion selbst berechnet, auf $< 10^{-15}$ relativ überein. Eine allgemeine
numerische Eigenwertlösung (`numpy.linalg.eigh`) ohne Symmetrieannahme liefert dieselben Werte (Abweichung $< 10^{-12}$).

---

## 3 Ergebnisse für alle $h_\text{Stahl}$

Für alle übrigen Höhen wurde genauso gerechnet (`auswertung.py`).
Umrechnung in SI: $1\ \text{g·cm}^2 = 10^{-7}\ \text{kg·m}^2$.

### Tabelle 1 – Masse, Schwerpunkt und Trägheitstensor im Schwerpunkt

Tensorelemente in g·cm², Schwerpunkt in mm (Ursprung = Mitte der flachen Oberseite).

| $h_\text{Stahl}$ / mm | $m$ / g | $z_S$ / mm | $J_{xx}$ | $J_{yy}$ | $J_{zz}$ | $J_{xy}$ | $J_{xz}$ | $J_{yz}$ |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 86.743 | -7.142 | 82.395 | 1277.665 | 1323.149 | 27.720 | 5.6e-04 | -1.3e-06 |
| 11 | 88.000 | -7.033 | 83.650 | 1302.796 | 1348.087 | 31.038 | 5.7e-04 | -1.1e-06 |
| 12 | 89.257 | -6.913 | 85.084 | 1328.107 | 1373.025 | 34.355 | 5.8e-04 | -9.3e-07 |
| 13 | 90.513 | -6.782 | 86.714 | 1353.613 | 1397.963 | 37.673 | 6.0e-04 | -7.2e-07 |
| 14 | 91.770 | -6.642 | 88.556 | 1379.331 | 1422.901 | 40.990 | 6.2e-04 | -4.9e-07 |
| 15 | 93.026 | -6.491 | 90.627 | 1405.278 | 1447.839 | 44.308 | 6.3e-04 | -2.5e-07 |
| 16 | 94.283 | -6.331 | 92.942 | 1431.469 | 1472.777 | 47.625 | 6.5e-04 | 1.6e-08 |
| 17 | 95.540 | -6.162 | 95.516 | 1457.919 | 1497.715 | 50.943 | 6.7e-04 | 2.9e-07 |
| 18 | 96.796 | -5.985 | 98.363 | 1484.642 | 1522.653 | 54.260 | 6.9e-04 | 5.8e-07 |
| 19 | 98.053 | -5.799 | 101.498 | 1511.653 | 1547.591 | 57.578 | 7.1e-04 | 8.8e-07 |
| 20 | 99.310 | -5.606 | 104.934 | 1538.965 | 1572.529 | 60.896 | 7.4e-04 | 1.2e-06 |

### Tabelle 2 – Hauptträgheitsmomente und Hauptachsen

$I_1 \le I_2 \le I_3$ in g·cm²; $\varphi$ = Drehwinkel der Hauptachse $\vec e_1$ gegen die $x$-Achse um $z$; Abweichung = größte relative Abweichung zu den von Fusion selbst berechneten Hauptmomenten.

| $h_\text{Stahl}$ / mm | $I_1$ | $I_2$ | $I_3$ | $\varphi$ / ° | $\vec e_1$ | $\vec e_2$ | $\vec e_3$ | Abw. zu Fusion |
|---:|---:|---:|---:|---:|:--|:--|:--|---:|
| 10 | 81.752 | 1278.307 | 1323.149 | -1.328 | (+0.9997, -0.0232, -0.0000) | (+0.0232, +0.9997, -0.0000) | (+0.0000, +0.0000, +1.0000) | 6.9e-16 |
| 11 | 82.860 | 1303.586 | 1348.087 | -1.457 | (+0.9997, -0.0254, -0.0000) | (+0.0254, +0.9997, -0.0000) | (+0.0000, +0.0000, +1.0000) | 4.9e-16 |
| 12 | 84.135 | 1329.055 | 1373.025 | -1.582 | (+0.9996, -0.0276, -0.0000) | (+0.0276, +0.9996, -0.0000) | (+0.0000, +0.0000, +1.0000) | 6.7e-16 |
| 13 | 85.595 | 1354.732 | 1397.963 | -1.702 | (+0.9996, -0.0297, -0.0000) | (+0.0297, +0.9996, -0.0000) | (+0.0000, +0.0000, +1.0000) | 6.6e-16 |
| 14 | 87.256 | 1380.632 | 1422.901 | -1.817 | (+0.9995, -0.0317, -0.0000) | (+0.0317, +0.9995, -0.0000) | (+0.0000, +0.0000, +1.0000) | 4.8e-16 |
| 15 | 89.136 | 1406.770 | 1447.839 | -1.928 | (+0.9994, -0.0336, -0.0000) | (+0.0336, +0.9994, -0.0000) | (+0.0000, +0.0000, +1.0000) | 3.1e-16 |
| 16 | 91.250 | 1433.161 | 1472.777 | -2.035 | (+0.9994, -0.0355, -0.0000) | (+0.0355, +0.9994, -0.0000) | (+0.0000, +0.0000, +1.0000) | 3.0e-16 |
| 17 | 93.613 | 1459.821 | 1497.715 | -2.138 | (+0.9993, -0.0373, -0.0000) | (+0.0373, +0.9993, -0.0000) | (+0.0000, +0.0000, +1.0000) | 3.0e-16 |
| 18 | 96.242 | 1486.763 | 1522.653 | -2.238 | (+0.9992, -0.0391, -0.0000) | (+0.0391, +0.9992, -0.0000) | (+0.0000, +0.0000, +1.0000) | 1.5e-16 |
| 19 | 99.151 | 1514.000 | 1547.591 | -2.334 | (+0.9992, -0.0407, -0.0000) | (+0.0407, +0.9992, -0.0000) | (+0.0000, +0.0000, +1.0000) | 2.9e-16 |
| 20 | 102.353 | 1541.546 | 1572.529 | -2.427 | (+0.9991, -0.0424, -0.0000) | (+0.0424, +0.9991, -0.0000) | (+0.0000, +0.0000, +1.0000) | 5.4e-16 |

### Beobachtungen

- Pro Millimeter Zylinderhöhe kommen $2 \cdot 0{,}628 = 1{,}257$ g Stahl dazu. Der Schwerpunkt wandert dabei von $z_S = -7{,}14$ mm auf $-5{,}61$ mm nach oben, weil das zusätzliche Material über der Oberseite liegt.
- $J_{xy}$ wächst linear mit $h_\text{Stahl}$ (je mm um 3,318 g·cm²). Dadurch dreht sich die Hauptachse $\vec e_1$ von $-1{,}33°$ auf $-2{,}43°$ aus der Längsachse heraus.
- $I_1$ (Drehung um die Längsachse) steigt um 25 %, $I_2$ um 21 % und $I_3$ um 19 %.
