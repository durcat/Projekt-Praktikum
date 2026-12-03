# Schwerpunkt des Wackelsteins für h_Stahl = 10 … 20 mm

Aus dem Fusion-Modell `wackelstein_v6` ausgelesen (Genauigkeit `VeryHighCalculationAccuracy`).
Gesamtkörper: Wackelstein (PLA) + zwei Stahlzylinder + Sensor+Akku.

Koordinaten: Ursprung in der Mitte der flachen Oberseite, x entlang der Kielachse, z nach oben.
Der tiefste Punkt des Steins (Auflagepunkt) liegt bei (0; 0; −19,5) mm.
Die Zylinder stecken 10 mm tief in der Bohrung und ragen um h_Stahl − 10 mm über die Oberseite hinaus.

## Gesamtschwerpunkt

| h_Stahl / mm | m / g | x_S / mm | y_S / mm | z_S / mm | Höhe über Auflagepunkt / mm | Abstand unter Oberseite / mm |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 86,743 | 0,0001 | 0,0000 | -7,142 | 12,358 | 7,142 |
| 11 | 88,000 | 0,0001 | 0,0000 | -7,033 | 12,467 | 7,033 |
| 12 | 89,257 | 0,0001 | 0,0000 | -6,913 | 12,587 | 6,913 |
| 13 | 90,513 | 0,0001 | 0,0000 | -6,782 | 12,718 | 6,782 |
| 14 | 91,770 | 0,0001 | 0,0000 | -6,642 | 12,858 | 6,642 |
| 15 | 93,026 | 0,0001 | 0,0000 | -6,491 | 13,009 | 6,491 |
| 16 | 94,283 | 0,0001 | 0,0000 | -6,331 | 13,169 | 6,331 |
| 17 | 95,540 | 0,0001 | 0,0000 | -6,162 | 13,338 | 6,162 |
| 18 | 96,796 | 0,0001 | 0,0000 | -5,985 | 13,515 | 5,985 |
| 19 | 98,053 | 0,0001 | 0,0000 | -5,799 | 13,701 | 5,799 |
| 20 | 99,310 | 0,0001 | 0,0000 | -5,606 | 13,894 | 5,606 |

x_S und y_S sind praktisch null: Der Körper ist bei einer Drehung um 180° um die z-Achse symmetrisch.
Der Rest von etwa 0,0001 mm ist Rechenungenauigkeit in Fusion.

## Schwerpunkte der einzelnen Körper (z in mm)

| h_Stahl / mm | Wackelstein | Cylinder 1 | Cylinder 2 | Sensor+Akku | m Zylinder / g |
|---:|---:|---:|---:|---:|---:|
| 10 | -7,429 | -5,000 | -5,000 | -8,100 | 6,283 |
| 11 | -7,429 | -4,500 | -4,500 | -8,100 | 6,912 |
| 12 | -7,429 | -4,000 | -4,000 | -8,100 | 7,540 |
| 13 | -7,429 | -3,500 | -3,500 | -8,100 | 8,168 |
| 14 | -7,429 | -3,000 | -3,000 | -8,100 | 8,796 |
| 15 | -7,429 | -2,500 | -2,500 | -8,100 | 9,425 |
| 16 | -7,429 | -2,000 | -2,000 | -8,100 | 10,053 |
| 17 | -7,429 | -1,500 | -1,500 | -8,100 | 10,681 |
| 18 | -7,429 | -1,000 | -1,000 | -8,100 | 11,310 |
| 19 | -7,429 | -0,500 | -0,500 | -8,100 | 11,938 |
| 20 | -7,429 | 0,000 | 0,000 | -8,100 | 12,566 |

x und y der Einzelkörper ändern sich nicht: Wackelstein und Sensor+Akku liegen bei (0; 0),
Cylinder 1 bei (44; −6) mm und Cylinder 2 bei (−44; 6) mm.

## Kontrolle

- Gesamtschwerpunkt selbst aus den Einzelkörpern berechnet (Σ mᵢ·rᵢ / Σ mᵢ): größte Abweichung zu Fusion 1.8e-15 mm.
- Zylinderschwerpunkt liegt bei allen Höhen genau bei z = h_Stahl/2 − 10 mm: ja.
