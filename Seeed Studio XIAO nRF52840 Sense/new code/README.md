# Wackelstein: Messen und Auswerten

Stand 26.11.2026. Neuer, schlankerer Code für den Seeed XIAO nRF52840 Sense, der kopfüber im
Wackelstein sitzt. Das Board misst alle 6 Achsen (Drehrate und Beschleunigung) und schickt sie
per Bluetooth an den Mac. Dort entsteht pro Messung eine CSV, und die Auswertung macht daraus
Bilder und Zahlen nach Garcia & Hubbard (1988), mit der Umkehrzeit im Mittelpunkt.

```
Board/code.py  ──Bluetooth──▶  messen.py  ──▶  messungen/NAME_PERSON_LÄNGEmm.csv
                                                        │
                               auswerten.py  ◀──────────┘  ──▶  auswertung/NAME_PERSON_LÄNGEmm/
```

Von Hand muss man nur die Programme starten. Welcher Stein (Eisenstablänge, Trägheitstensor) zu
einer Messung gehört, steht im Dateinamen, den Rest erledigen die Programme selbst.


## Was in diesem Ordner liegt

| Datei | Wofür |
|---|---|
| `Board/code.py` | Programm für das Board (CircuitPython) |
| `messen.command` / `messen.bat` | startet das Messprogramm (Mac / Windows) |
| `messen.py` | verbindet sich mit dem Board, nimmt Messungen auf und speichert sie als CSV |
| `auswerten.command` / `auswerten.bat` | startet die Auswertung (Mac / Windows) |
| `auswerten.py` | Bilder und Zahlen zu jeder Messung, Übersicht über alle Messungen |
| `stein.py` | der Stein als Modell: Masse, Schwerpunkt, Trägheitstensor, Form der Unterseite, Rollbedingung, Energien, Bewegungsgleichungen. Wird von beiden Programmen benutzt |
| `requirements.txt` | die Python-Pakete |
| `messungen/` | die CSV-Dateien, entsteht beim ersten Speichern von selbst |
| `auswertung/` | Bilder und Ergebnisse, entsteht bei der ersten Auswertung von selbst |

Alle Pfade sind relativ zu diesem Ordner. Man kann ihn also verschieben oder kopieren, wohin man
will, es funktioniert überall gleich.


## Einrichten (einmal)

**Python.** Die Startdateien benutzen die Python-Umgebung `science`, die es schon von den alten
Programmen gibt (Mac `~/venvs/science`, Windows `C:\venvs\science`). Beim Start prüfen sie, ob
alle Pakete aus `requirements.txt` da sind. Fehlt die Umgebung oder ein Paket, wird das einmalig
nachinstalliert (braucht Internet, dauert ein paar Minuten). Dafür muss ein Python ab Version
3.10 auf dem Rechner sein, am Mac z. B. über Homebrew (`brew install python`).
Die Umgebung liegt absichtlich nicht hier im Ordner: Documents wird über iCloud synchronisiert,
und ein paar Tausend Paketdateien gehören da nicht hin.

**Bluetooth am Mac.** Beim ersten Start fragt macOS, ob das Terminal Bluetooth benutzen darf.
Erlauben. Falls man das einmal abgelehnt hat: Systemeinstellungen → Datenschutz & Sicherheit →
Bluetooth → Terminal einschalten.

**Doppelklick geht nicht?** Wenn der Ordner z. B. über einen USB-Stick kopiert wurde, fehlt den
`.command`-Dateien manchmal das Recht, ausgeführt zu werden. Im Terminal in diesem Ordner:

```bash
chmod +x *.command
```


## Board vorbereiten

1. Board per USB-C anstecken. Es erscheint als Laufwerk **CIRCUITPY**.
2. `Board/code.py` auf CIRCUITPY kopieren und die alte `code.py` dort ersetzen. Das Board startet
   von selbst neu.
3. In `CIRCUITPY/lib` muss die Bibliothek `adafruit_ble` liegen (ist von der alten Firmware schon
   da). Falls nicht: `circup install adafruit_ble`.
4. USB abziehen, das Board läuft auf Akku weiter und meldet sich per Bluetooth als
   **Wackelstein**.

Die alten Programme (`ble_empfang.py`, `imu_live.py`) finden das Board mit dem neuen Code nicht
mehr, das Protokoll ist ein anderes. Wer zurück will, kopiert einfach die alte `code.py` wieder
drauf.

**Einstellungen** stehen oben in `Board/code.py`:

| Name | Standard | Möglich |
|---|---|---|
| `ABTASTRATE` | 416 Messungen pro Sekunde | 104, 208, 416, 833 |
| `BEREICH_G` | ±16 g | 2, 4, 8, 16 |
| `BEREICH_DPS` | ±2000 °/s | 250, 500, 1000, 2000 |

**Strom sparen.** Der Sensor misst nur, solange das Messprogramm verbunden ist, sonst schläft er. Beim Messen schickt das Board nur volle Pakete (spätestens alle 0,1 s) und schläft dazwischen, in den Pausen bittet es den Mac um ein langes Verbindungsintervall (100 ms). Die Prozentangabe zum Akku ist nur ein Richtwert aus der Spannung: Unter etwa 3,7 V ist die Kennlinie so flach, dass schon 0,05 V Spannungseinbruch beim Funken mehrere Prozent ausmachen. Echter Verbrauch sind etwa 5 bis 15 mA, ein voller 250-mAh-Akku reicht also viele Stunden.

416 Hz reicht gut, die schnellste Bewegung (das Kippen) liegt bei etwa 7 Hz. 833 Hz gehen auch,
dann kommt der Funk aber eher nicht hinterher und es fehlen Messwerte. Am Mac muss man nichts
anpassen, das Board schickt seine Einstellungen beim Start jeder Messung mit.

**Einbau und Achsen.** Das Board liegt kopfüber im Stein (Bauteilseite nach unten), seine lange
Achse entlang der langen Achse des Steins. Die USB-Buchse zeigt zu einer der beiden Spitzen.
`messen.py` dreht die Sensorachsen ins Körpersystem des Steins, wie es auch im Fusion-Modell
steht:

- **x**: lange Achse, von Spitze zu Spitze. **+x zeigt zu der Spitze gegenüber der USB-Buchse.**
- **y**: Querachse, von Seite zu Seite
- **z**: nach oben

Sitzt das Board ein wenig schief in der Tasche, macht das nichts: Bei der Kalibrierung wird die
Schwerkraft in Ruhe genau auf die z-Achse gedreht. Ob das Board mit der USB-Buchse zur einen oder
zur anderen Spitze zeigt, ist für die Physik egal (eine halbe Drehung um z ändert am
Trägheitstensor nichts), nur das Vorzeichen von Kippwinkel und Position dreht sich dann um.


## Messen

Doppelklick auf **`messen.command`** (Windows: `messen.bat`). Das Programm sucht das Board,
verbindet sich, zeigt den Akkustand und wartet auf Befehle:

| Eingabe | Was passiert |
|---|---|
| `-k -csv messung1` | Kiko misst (Eisenstab 20 mm) → `messungen/messung1_kiko_20mm.csv` |
| `-j -15 -csv messung1` | Janosch misst, Eisenstab 15 mm → `messungen/messung1_janosch_15mm.csv` |
| `end` | Messung beenden und speichern, danach ist das Programm bereit für die nächste |
| `abbruch` | laufende Messung verwerfen |
| `akku` | Akkustand anzeigen |
| `hilfe` | alle Befehle |
| `exit` | Programm beenden (eine laufende Messung wird vorher gespeichert) |

Die Reihenfolge ist egal (`-csv test -k` geht auch). Die Länge darf auch als `-12,5` oder `-12.5mm`
kommen, und mit `-k -14 -csv test` misst Kiko ausnahmsweise mit 14 mm. Leerzeichen im Namen werden
zu `_`, Umlaute ausgeschrieben. Gibt es den Namen schon, wird `_2`, `_3` … angehängt, es wird nie
etwas überschrieben.

**Ablauf einer Messung**

1. Stein flach und ruhig hinlegen.
2. Startbefehl eingeben, z. B. `-k -csv messung1`.
3. Etwa 1 s nicht anfassen. Aus dieser Ruhephase werden der Nullpunkt des Gyroskops und die
   Senkrechte bestimmt (Kalibrierung).
4. Sobald **„Kalibriert“** erscheint, den Stein andrehen oder anstoßen. Wer zu früh andreht,
   verliert nichts: Gespeichert wird alles ab dem Startbefehl, und die Ruhephase darf dann auch
   am Ende liegen, wenn der Stein wieder still liegt. Die Lage wird von dort aus rückwärts
   gerechnet. Ganz ohne Ruhephase wird der Gyro-Nullpunkt aber ungenau. Alle 2 s zeigt das
   Programm Spin und Wackeln an.
5. Ausschwingen lassen und **`end`** tippen, am besten bevor jemand den Stein anfasst. (Wird er
   vorher hochgehoben, schneidet die Auswertung das Ende ab, siehe unten.)

Nach `end` rechnet das Programm kurz und zeigt eine Zusammenfassung: Dauer, Zahl der Messwerte,
tatsächliche Messrate, verlorene Werte, ob der Spin das Vorzeichen gewechselt hat, größte Winkel,
wie weit der Stein gewandert ist, Akkustand.

**Was dabei im Hintergrund passiert.** Der Sensor sammelt die Messwerte in seinem eigenen
Zwischenspeicher (FIFO). Das Board holt ihn laufend ab und schickt Pakete mit je 14 Messpunkten,
jeweils mit einer laufenden Nummer und der Board-Uhrzeit. Auf dem Board wird nichts gespeichert,
der Mac sammelt alles und setzt erst beim `end` die CSV zusammen. Aus den Nummern und Uhrzeiten
bestimmt `messen.py` die tatsächliche Messrate (der Takt des Sensors weicht etwa 1 % vom Sollwert
ab, statt 416 Hz sind es meist um 420 Hz). Kommt der Funk einmal nicht hinterher, meldet das Board
die Lücke, und die Zeitachse bleibt trotzdem richtig. Reißt die Verbindung während einer Messung
ab, wird gespeichert, was bis dahin angekommen ist, und das Programm verbindet sich neu.


## Die CSV-Datei

Oben stehen Zeilen mit `#`, jeweils `schlüssel,wert`: Name, Person, Eisenstablänge, Datum,
Board-Version, Soll- und gemessene Rate, Messbereiche, Zahl der Messwerte und der verlorenen
Werte, Anfang und Ende der Ruhephase für die Kalibrierung, Gyro-Nullpunkt, Einbaukorrektur in Grad, Akkuspannung, welches
Modell des Steins benutzt wurde und die Achsenkonvention. Danach die Spalten:

| Spalte | Bedeutung |
|---|---|
| `t_s` | Zeit in s, 0 = Startbefehl |
| `ax_m_s2`, `ay_m_s2`, `az_m_s2` | Beschleunigungssensor im Körpersystem in m/s². In Ruhe ist `az` ≈ +9,81 |
| `wx_rad_s`, `wy_rad_s`, `wz_rad_s` | Drehrate im Körpersystem in rad/s, Gyro-Nullpunkt schon abgezogen |
| `kipp_grad` | Kippwinkel θ_K = asin(u_x) in °, um die Querachse. > 0: die +x-Spitze ist oben |
| `roll_grad` | Rollwinkel θ_R = asin(u_y) in °, um die lange Achse. > 0: die +y-Seite ist oben |
| `dreh_grad` | Drehwinkel ψ um die Senkrechte in °, Richtung der langen Achse gegenüber dem Start, läuft weiter über 360° hinaus |
| `spin_rad_s` | Spin n = u·ω in rad/s, die Drehrate um die Senkrechte. > 0: von oben gesehen gegen den Uhrzeigersinn |
| `x_mm`, `y_mm` | wo der Sensor auf dem Boden steht, in mm, 0 = Ort in der Ruhephase der Kalibrierung. x zeigt in die Richtung, in die dort die lange Achse (+x) zeigte |

Dabei ist **u** die Senkrechte (Einheitsvektor nach oben), ausgedrückt im Körpersystem des Steins.
Kippen, Rollen und Drehen sind also sauber getrennt: Kippen ist die Bewegung von Spitze zu Spitze,
Rollen die über die Breite, Drehen und Spin die Drehung um die Senkrechte.


## Auswerten

Doppelklick auf **`auswerten.command`** (Windows: `auswerten.bat`). Ausgewertet wird jede Messung in `messungen/`, die neu ist
oder sich seit der letzten Auswertung geändert hat. Danach öffnet sich der Ordner mit den
Ergebnissen. Im Terminal geht außerdem:

```bash
./auswerten.command messung1
```

wertet nur Messungen aus, deren Dateiname mit `messung1` beginnt, und

```bash
./auswerten.command --alle
```

wertet alles neu aus (z. B. nachdem man in `auswerten.py` oder `stein.py` etwas geändert hat).

**Welcher Stein?** Aus `messung1_kiko_20mm.csv` liest die Auswertung die Eisenstablänge 20 mm und
nimmt Masse, Schwerpunkt und Trägheitstensor aus `stein.py`. Für 10 bis 20 mm stehen dort die
Werte aus Fusion (wackelstein_v6). Andere Längen rechnet `stein.py` selbst: Stein ohne Stäbe plus
zwei Stahlzylinder (Ø 10 mm, 8,0 g/cm³, 10 mm tief im Stein, bei x = ±44 mm, y = ∓6 mm) mit dem
Satz von Steiner. Dieses Rechenmodell trifft die Fusion-Tabelle auf etwa 10⁻⁷ g·cm². Benennt man
eine Datei so um, dass keine Länge mehr im Namen steht, nimmt die Auswertung die Angaben aus dem
Kopf der CSV.

Alle Bilder tragen oben dieselben Angaben: Messung, Person, Stablänge, Datum, Masse M,
Schwerpunkthöhe a über dem Auflagepunkt, Kielwinkel (um so viel sind die Hauptachsen gegen die
Form gedreht), Messrate, die Hauptträgheitsmomente I₁/I₂/I₃ und die Krümmungsradien ρ_x, ρ_y der
Unterseite am Auflagepunkt.

### Die Bilder einer Messung (`auswertung/<messung>/`, jeweils PNG und PDF)

1. **Rohdaten**: alle 6 Achsen, Kalibrierzeit grau, Loslassen t₀ und Umkehr t_r als Linien. Die
   Farbe steht für die Achse (x orange, y blau, z grün).
2. **Winkel**: Kippen, Rollen, Drehen (in Umdrehungen) und Spin, gemessen und über die
   Schwingungen gemittelt (Gauß-Fenster σ = 0,25 s, verschiebt nichts und schießt nicht über).
3. **Umkehrzeit** (das wichtigste Bild): Spin mit t₀, t_r und dem Pfeil Δt_r = t_r − t₀, dazu das
   angepasste Spinmodell (Gl. 45) und die Simulation der Bewegungsgleichungen (Gl. 8a), darunter
   die Residuen und alle Zahlen: gemessene Umkehrzeit mit Unsicherheit, K aus dem Fit und direkt
   aus Gl. (41), K aus dem Modell, Vorhersage nach Gl. (46′), Umkehrzeit der Simulation und
   ε_rms (Gl. 54).
4. **Energie zwischen Spin und Schwingung**: Gesamtenergie E, Spinenergie ½ I₃ n² und
   Schwingungsenergie E₀ (Gl. 43). Dann der direkte Test von Gl. (41): I₃ dn/dt gegen E₀ muss eine
   Gerade mit Steigung K sein. Unten K aus dem Modell abhängig von der Schwingungsamplitude.
5. **Energien und Rollbedingung**: Drehenergie, Schwerpunktbewegung und Lageenergie; die Energie
   in der Kipp- und Rollschwingung (logarithmisch) mit der Rutschgrenze E_ms (Gl. 22); unten der
   Reibungskoeffizient, den der Stein bräuchte, um nicht zu rutschen.
6. **Moden**: Spektrogramme der Kipp- und Rollschwingung (in Modalkoordinaten, also schon um den
   Kielwinkel entkoppelt) mit den Frequenzen des linearen Modells, darunter die Amplituden und ihr
   exponentielles Wachstum γ.
7. **Simulation**: Spin und E₀ gemessen gegen simuliert, und die ersten 2,5 s nach dem Loslassen
   Schwingung für Schwingung. Grau hinterlegt ist der Bereich, über den ε_rms gebildet wird.
8. **Position**: der Weg des Sensors auf dem Boden, nach der Zeit eingefärbt, und x, y über t.

Dazu `ergebnis.txt` (alle Zahlen zum Nachlesen) und `ergebnis.json`.

### Über alle Messungen (`auswertung/`)

- `zusammenfassung.csv`: eine Zeile pro Messung mit allen Kennzahlen, gut für Excel oder ein
  eigenes Skript.
- `umkehrzeiten.png/.pdf`: gemessene Umkehrzeit gegen |n_i|, nach Stablänge eingefärbt, mit der
  Vorhersage nach Gl. (46′), und gemessen gegen vorhergesagt.

### Wie die Auswertung eine Messung einordnet

| Art | Woran erkannt |
|---|---|
| **Umkehr** | angedreht, der gemittelte Spin wechselt danach das Vorzeichen |
| **keine Umkehr** | angedreht, aber in der stabilen Richtung. Statt der Umkehrzeit gibt es die Zeit, bis der Spin auf die Hälfte gefallen ist |
| **Anstoß** | ohne Spin angestoßen, der Spin baut sich von selbst auf |
| **kein Spin** | bewegt, aber der gemittelte Spin bleibt unter 0,1 rad/s |
| **keine Bewegung** | der Stein lag die ganze Zeit still |

t₀ ist beim Andrehen das Maximum des Spins direkt nach dem Andrehen (dann hat die Hand
losgelassen), beim Anstoß der Beginn der Bewegung. t_r ist der Nulldurchgang des gemittelten Spins.
Die Unsicherheit von Δt_r kommt daher, wie flach das Maximum bei t₀ ist und über welche Zeit der
ungemittelte Spin um t_r herum hin und her wechselt.

**Hochgehoben.** Beim Wackeln auf dem Tisch bleibt die Neigung des Steins weit unter 45°. Ist er
nach der Kalibrierung stärker geneigt, hat ihn jemand in die Hand genommen. Ausgewertet wird dann
nur bis kurz vorher, und das steht auch in den Bildern. Die Grenze steht oben in `auswerten.py`
(`HOCHGEHOBEN_GRAD`).


## Die Physik dahinter

Die Gleichungsnummern beziehen sich auf Garcia & Hubbard, Proc. R. Soc. Lond. A 418, 165–197
(1988), wie in der Ausarbeitung (Einlage 2).

**Lage.** Die Lage des Steins kommt aus dem Gyroskop: Die Drehraten werden als Quaternion
aufintegriert. Der Beschleunigungssensor korrigiert die Neigung nur, solange der Stein ruht. Beim
Wackeln misst er nämlich nicht nur die Schwerkraft, sondern auch die Beschleunigung des Sensors
selbst, und die ist beim Kippen etwa 2,5-mal so groß wie der Anteil der Schwerkraft, der von der
Neigung kommt, und zeigt in die Gegenrichtung. Ein Filter, der in der Bewegung dem
Beschleunigungssensor folgt, liegt deshalb grob daneben. Das war der Hauptfehler im alten Code.

**Spin.** n = u·ω, die Drehrate um die Senkrechte. Die Senkrechte selbst ändert sich nach
du/dt = u × ω (Gl. 3).

**Position.** Doppelt integrierte Beschleunigung driftet in Sekunden weg. Stattdessen wird die
Rollbedingung benutzt (Gl. 6): Beim Rollen ohne Gleiten ruht der Auflagepunkt p in jedem Moment,
der Sensor am Ort s bewegt sich also mit v = ω × (s − p). Die Unterseite ist ein halbes Ellipsoid
mit den Halbachsen A = 81,25 mm, B = C = 19,5 mm, der Auflagepunkt ist
p(u) = −D u / √(uᵀ D u) mit D = diag(A², B², C²).

**Energien.** Drehung ½ ωᵀ J ω, Schwerpunktbewegung ½ M v_S², Lage M g h_S(u). Davon steckt
½ I₃ n² im Spin, der Rest ist die Schwingungsenergie E₀ = E − ½ I₃ n² (Gl. 43).

**Spinmodell und Umkehrzeit.** Über die Schwingungen gemittelt treibt die Schwingung den Spin
mit dem Drehmoment K E₀ (Gl. 41). Mit E₀ = ½ I₃ (n₀² − n²) wird daraus dn/dt = ½ K (n₀² − n²)
(Gl. 44) und

n(t) = n₀ tanh(½ K n₀ (t − t_r))  (Gl. 45),

mit ½ I₃ n₀² = E. Die Umkehrzeit hängt nur davon ab, welcher Anteil p der Anfangsenergie im Spin
steckt:

Δt_r = ln[(1 + √p)² / (1 − p)] / (K n₀)  (Gl. 46′).

Die Auswertung passt Gl. (45) an den gemessenen Spin an (n₀ aus der gemessenen Energie, frei sind
K und t_r), testet Gl. (41) direkt und vergleicht beides mit K aus dem Modell.

**K aus dem Modell.** `stein.py` löst die vollen Bewegungsgleichungen des rollenden starren Körpers
(Gl. 8a, mit I′ = J + M(|r|² E − r rᵀ)) für eine kleine, reine Kipp- bzw. Rollschwingung ohne Spin
und liest K aus dem Anstieg des Spins ab. Für den Stein mit 20-mm-Stäben kommt heraus:
K_Kippen ≈ −0,58 und K_Rollen ≈ +0,06. Die Kippschwingung dreht einen Spin n > 0 (von oben gegen
den Uhrzeigersinn) also schnell um. Ein Spin n < 0 wird nur über die Rollschwingung und etwa
zehnmal langsamer umgedreht, meist bremst die Reibung ihn vorher ab.

**Moden.** Für kleine Winkel ohne Spin gibt es zwei Schwingungen: Kippen (Modell ≈ 6,8 Hz) und
Rollen (≈ 2,2 Hz, beides für 20 mm). Massenmatrix ist der Trägheitstensor um den Auflagepunkt, die
Steifigkeit M g (ρ − a). Der Kielwinkel J_xy koppelt die beiden ein wenig, deshalb wird in
Modalkoordinaten ausgewertet.

**Rutschgrenze.** Ab der Schwingungsenergie E_ms / (M g a) = ½ μ² α² φ / (1 − φ) (Gl. 22) reicht die
Haftreibung nicht mehr und der Stein rutscht. Dann gilt die Rollbedingung nicht, und Position und
Simulation werden ungenau.

**Vergleich.** Die Simulation startet mit der gemessenen Lage und Drehrate bei t₀. Als Maß, wie
gut gemessener und simulierter Spin übereinstimmen, dient ε_rms = ‖n_gemessen − n_Modell‖ /
‖n_gemessen‖ (Gl. 54).


## Annahmen und Grenzen

- **K hängt von der Amplitude ab.** Das K bei Garcia & Hubbard gilt für kleine Schwingungen. Beim
  langgestreckten Ellipsoid fällt K für die Kippschwingung schon bei einigen Grad deutlich ab
  (etwa −0,58 bei 0,3°, −0,22 bei 8°). Gl. (46′) mit dem K für kleine Amplituden sagt deshalb eine
  zu kurze Umkehrzeit voraus. Bild 4 zeigt K über der Amplitude und die gemessene Amplitude.
- **Die Kippfrequenz sinkt bei großen Winkeln**, weil der Krümmungsradius der Unterseite neben
  dem tiefsten Punkt kleiner wird (339 mm unten, etwa 265 mm bei 6°). Gemessen sind dann eher
  5,9 Hz statt 6,8 Hz.
- **Bei schnellem Spin taucht die Kippfrequenz auch im Rollwinkel auf.** Das ist Kinematik (die
  Winkel werden in einem mitdrehenden System gemessen), keine echte Rollschwingung.
- **Ruhelage als Nullpunkt.** Kipp- und Rollwinkel 0 heißt: so, wie der Stein bei der Kalibrierung
  lag. Schon ein Schwerpunkt, der seitlich um Bruchteile eines Millimeters verschoben ist, lässt
  den Stein merklich schräg ruhen (ρ_y − a ist nur etwa 6 mm). Das steckt dann in der
  Einbaukorrektur.
- **Reibung angenommen.** Für die Rutschgrenze ist μ = 0,3 angenommen (PLA auf Glas). Wenn möglich
  messen und oben in `auswerten.py` bei `REIBUNG_ANGENOMMEN` eintragen.
- **Sensorort angenommen**: Mitte der Tasche „Sensor+Akku“, (0, 0, −8,1) mm. Geht nur in die
  Position ein, und da kaum.
- **Nicht im Trägheitstensor**: der Deckel. Außerdem sind beide Stäbe gleich lang angenommen.
- **Position nur beim Rollen.** Rutscht der Stein oder wird er geschoben, stimmt die Position
  nicht mehr. Kleine Fehler summieren sich mit der Zeit.
- **Das Modell kennt keine Verluste.** Nach der Umkehr bremst die Reibung den Spin immer stärker.
  Deshalb werden Spinmodell und Simulation nur bis kurz nach der Umkehr verglichen, beim Anstoß nur
  der Anstieg bis zur Hälfte des größten Spins, und ohne Umkehr nur, bis der Spin auf die Hälfte
  gefallen ist.


## Wenn etwas nicht klappt

| Problem | Ursache | Was hilft |
|---|---|---|
| „Board nicht gefunden“ hört nicht auf | Board aus, Akku leer, zu weit weg, oder noch mit einem anderen Programm verbunden | Board per USB anstecken, andere Terminalfenster mit dem Messprogramm schließen |
| „Bluetooth nicht bereit“ | Bluetooth am Rechner aus oder Terminal hat keine Freigabe | Bluetooth an, Freigabe siehe *Einrichten* |
| „Das Board antwortet nicht auf START“ | auf dem Board läuft noch der alte Code | `Board/code.py` aufspielen |
| „Der Stein liegt noch nicht ruhig“ | Stein oder Tisch wackelt. Die Meldung nennt beide Streuungen und ihre Grenzen | warten, Tisch nicht berühren. Grenzen stehen oben in `messen.py` (`GRENZE_GYRO`, `GRENZE_BESCHL`) |
| „Die Messwerte kommen nicht durch“ | auf dem Board läuft eine ältere `code.py` (vor dem 26.11. abends) oder die Funkverbindung hängt | aktuelle `Board/code.py` aufspielen, Board kurz aus- und einschalten |
| „Nicht gespeichert: Die Messung ist zu kurz“ | `end` kam nach weniger als 2 s | länger messen |
| „!! Der Stein hat sich nicht bewegt“ | `end` zu früh, oder die Bewegung lag vor dem Startbefehl | Startbefehl tippen, dann andrehen, dann `end` |
| „Ruhephase … nicht ganz ruhig“ | der Stein lag während der ganzen Messung nie 1 s still | vor dem Andrehen kurz liegen lassen oder am Ende ausschwingen lassen |
| „!! Seit … s kommen keine Messwerte mehr vom Board“ oder „Der Datenstrom ist abgerissen“ | Akku fast leer (unter etwa 3,7 V bricht die Spannung beim Senden ein) oder Funkverbindung weg | Akku laden. Zum Prüfen einmal mit USB-Kabel am Board messen: Läuft es dann durch, war es der Akku |
| „Funk kam nicht hinterher, … Messwerte fehlen“ | Funkverbindung zu langsam | näher an den Mac. Die Lücken stehen in der CSV, die Auswertung überbrückt sie |
| Hinweis „Sensor … geneigt“ nach dem Speichern | Stein lag bei der Kalibrierung schräg oder Board sitzt schief | flach hinlegen, Sitz des Boards prüfen |
| Auswertung: „Keine auswertbare Drehung erkannt“ | Spin blieb unter 0,1 rad/s | Messung zu früh beendet oder nur wenig angestoßen |
| `permission denied` bei `.command` | Datei nicht ausführbar | `chmod +x *.command` |
| Board reagiert gar nicht | z. B. Akku leer | per USB anstecken. Fehlermeldungen zeigt die serielle Konsole (115200 Baud), am Mac z. B. `screen /dev/tty.usbmodem* 115200` |

Kann eine Messung nicht ausgerechnet werden, speichert `messen.py` wenigstens die Rohwerte als
`NAME_roh.csv`, damit nichts verloren geht.
