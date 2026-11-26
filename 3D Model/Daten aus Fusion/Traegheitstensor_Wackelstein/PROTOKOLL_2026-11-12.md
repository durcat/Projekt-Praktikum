# Protokoll 12.11.2026 – Wackelstein: Material, Sensor-Box, Trägheitstensor

Fusion-Dokument: `wackelstein_v6` (Default Project), am Ende des Tages gespeichert.
Bearbeitung über die Fusion-API (Python-Skripte) mit Claude Code.

## 1 Ausgangszustand

- Modell: halbes Ellipsoid (Parameter `a_halb` = 81,25 mm, `b_halb` = 19,5 mm, Tiefe 19,5 mm), flache Oberseite bei z = 0, Unterseite bei z < 0.
- Körper: `Wackelstein`, `Cylinder 1`, `Cylinder 2`. Alle drei hatten das Material `Steel_gemessen` (8,0 g/cm³).
- Tasche in der Oberseite: Falz 35 × 23,5 × 1,6 mm (`Falz_L/B/T`), darunter die Tasche 33 × 20 × 13 mm (`Tasche_L/B/T`), zentriert im Ursprung, z = −14,6 … −1,6 mm.
- Stahlzylinder: d = 10 mm (`d_Stahl`), Bohrung d = 10,3 mm (`d_Stahl + Spiel`), Bohrungstiefe `T_Stahl` = 10 mm, Höhe `h_Stahl` = 10 mm, Position (±44, ∓6) mm (`x_St`, `y_St`).

## 2 Material PLA für den Wackelstein

- Fusion hat kein fertiges PLA-Material. Deshalb wurde „Plastic“ (Fusion Material Library) ins Design kopiert und `PLA` genannt.
- Dichte auf **1,24 g/cm³** (1240 kg/m³) gesetzt, typischer Datenblattwert. Je nach Filament liegt PLA bei 1,21–1,25 g/cm³; bei Bedarf anpassen.
- Nur dem Körper `Wackelstein` zugewiesen. Masse: 424,6 g (Stahl) → **65,8 g**. Die Zylinder bleiben `Steel_gemessen`.

## 3 Box „Sensor+Akku“

- In Fusion war eine Box (BoxPrimitive1 + MoveFace1, 33 × 20 × 13 mm) bei x 0…33, y −20…0 angelegt und mit dem Wackelstein vereinigt worden.
- Ziel war, sie in der xy-Ebene zu zentrieren. Box-Primitives lassen sich per API nicht bearbeiten, und Move Face schlug fehl. Deshalb wurden BoxPrimitive1 und MoveFace1 gelöscht und durch die Skizze „Box zentriert“ (Mittelpunkt-Rechteck 33 × 20 mm) plus Extrusion um 13 mm ersetzt.
- Die Box passt genau in die Tasche. Darum ist sie ein **eigener Körper** und nicht mit dem Wackelstein vereinigt; der erste Versuch, sie zu vereinigen, wurde wieder entfernt.
- Körper in **„Sensor+Akku“** umbenannt. Das Feature „Sensor+Akku absenken“ verschiebt ihn um −14,6 mm in z. Er sitzt jetzt bei x −16,5…16,5, y −10…10, z −14,6…−1,6 mm, bündig in der Tasche, ohne Überschneidung (geprüft).
- Masse auf **8,38 g** gesetzt. Dafür gibt es das eigene Material „Sensor+Akku (8,38 g)“ mit der Ersatzdichte 8,38 g / 8,58 cm³ = **0,977 g/cm³**. Ändert sich die Größe der Box, ändert sich auch ihre Masse.

## 4 Trägheitstensor für h_Stahl = 10 … 20 mm

Vorgehen (Details in `Traegheitstensor/README.md`):

1. Für jede Länge `h_Stahl` in Fusion setzen (10, 11, …, 20 mm, also 11 Werte). Fusion baut das Modell neu auf.
2. Den Tensor des Gesamtkörpers bezogen auf den Ursprung aus Fusion lesen (`VeryHighCalculationAccuracy`), dazu Masse und Schwerpunkt.
3. Mit Steiner in den Schwerpunkt verschieben und diagonalisieren. Abgleich mit Fusions eigenen Hauptmomenten: Übereinstimmung < 10⁻¹² relativ.
4. Danach `h_Stahl` wieder auf 10 mm stellen.

Wichtige Annahme: `T_Stahl` bleibt 10 mm. Die Zylinder wachsen deshalb nach **+z** und ragen um h − 10 mm über die Oberseite hinaus. Belegt durch die Rohdaten: Zylinder-Schwerpunkt bei z = h/2 − 10 mm, PLA-Masse bei allen Längen konstant. Falls die Zylinder stattdessen tiefer in den Stein sollen: Der Stein ist unter den Zylindern nur etwa 15 mm dick.

Symmetrie: Bei 180° Drehung um z geht der Körper in sich über, also J_xz = J_yz = 0. Damit gilt I₃ = J_zz, und der Kielwinkel folgt aus tan 2φ = 2J_xy / (J_xx − J_yy). J_xy entsteht nur durch den Versatz y_St der Zylinder: J_xy = 2·x_St·y_St·(m_Stahl − m_Bohrung).

| h / mm | m / g | z_S / mm | I₁ / g·cm² | I₂ / g·cm² | I₃ / g·cm² | Kielwinkel φ / ° |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 86,743 | −7,142 | 81,752 | 1278,307 | 1323,149 | −1,3278 |
| 11 | 88,000 | −7,033 | 82,860 | 1303,586 | 1348,087 | −1,4574 |
| 12 | 89,257 | −6,913 | 84,135 | 1329,055 | 1373,025 | −1,5820 |
| 13 | 90,513 | −6,782 | 85,595 | 1354,732 | 1397,963 | −1,7018 |
| 14 | 91,770 | −6,642 | 87,256 | 1380,632 | 1422,901 | −1,8171 |
| 15 | 93,026 | −6,491 | 89,136 | 1406,770 | 1447,839 | −1,9281 |
| 16 | 94,283 | −6,331 | 91,250 | 1433,161 | 1472,777 | −2,0352 |
| 17 | 95,540 | −6,162 | 93,613 | 1459,821 | 1497,715 | −2,1384 |
| 18 | 96,796 | −5,985 | 96,242 | 1486,763 | 1522,653 | −2,2381 |
| 19 | 98,053 | −5,799 | 99,151 | 1514,000 | 1547,591 | −2,3343 |
| 20 | 99,310 | −5,606 | 102,353 | 1541,546 | 1572,529 | −2,4272 |

Ein negativer φ bedeutet: Von oben (+z) gesehen ist die Hauptachse e₁ im Uhrzeigersinn gegen die Kielachse (x) gedreht.

## 5 Dateien

| Datei | Inhalt |
|---|---|
| `Traegheitstensor/README.md` | Herleitung, Zahlenbeispiel h = 10 mm, alle Tabellen |
| `Traegheitstensor/tensoren.pdf` (+ `.tex`) | Alle Tensoren als Matrizen: J⁽ᴼ⁾, J⁽ˢ⁾, Q, diagonalisierter Tensor, Kielwinkel |
| `Traegheitstensor/tensoren_kielwinkel.md` | Tensoren und Kielwinkel als Markdown |
| `Traegheitstensor/ergebnisse.csv` | Alle Werte maschinenlesbar |
| `Traegheitstensor/fusion_rohdaten.json` | Rohdaten aus Fusion, auch je Körper |
| `Traegheitstensor/auswertung.py`, `tensoren_pdf.py` | Skripte; rechnen alles aus den Rohdaten nach |

## 6 Offene Punkte

- PLA-Dichte mit dem tatsächlichen Filament abgleichen (1,24 g/cm³ angenommen).
- Klären, ob längere Stahlzylinder oben herausragen sollen oder ob `T_Stahl` mitwachsen muss.
- 8,38 g für Sensor+Akku ist als homogene Masse gerechnet. Der echte Schwerpunkt der Elektronik kann davon abweichen.
- Laut Kursregeln gehören alle Materialien ins elektronische Laborbuch (eLabFTW). Dieses Protokoll und die Dateien dort als Tageseintrag anhängen.
