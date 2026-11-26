# IMU-Messkette XIAO nRF52840 Sense: Anleitung (Mac + Windows)

Stand 29.10.2026. Beschreibt alles, was heute neu dazugekommen ist, und wie man es auf
beiden Rechnern benutzt. Wie der Code **auf dem Board** im Detail funktioniert, steht in
[`Code auf Board/code_erklaert.md`](Code%20auf%20Board/code_erklaert.md).

---

## Inhalt

1. [Überblick: was es jetzt gibt](#1-überblick-was-es-jetzt-gibt)
2. [Einrichten](#2-einrichten)
3. [Board vorbereiten (Firmware v3)](#3-board-vorbereiten-firmware-v3)
4. [Achsentest](#4-achsentest)
5. [Messung aufnehmen: `ble_empfang.py`](#5-messung-aufnehmen-ble_empfangpy)
6. [Live-3D-Ansicht: `imu_live.py`](#6-live-3d-ansicht-imu_livepy)
7. [Messung auswerten: `imu_3d_viewer.py`](#7-messung-auswerten-imu_3d_viewerpy)
8. [Optionen: Rate und Messbereiche](#8-optionen-rate-und-messbereiche)
9. [Das CSV-Format](#9-das-csv-format)
10. [Akkuanzeige](#10-akkuanzeige)
11. [Fehlersuche](#11-fehlersuche)
12. [Grenzen](#12-grenzen)
13. [Alle Dateien im Überblick](#13-alle-dateien-im-überblick)
14. [Was sich gegenüber vorher geändert hat](#14-was-sich-gegenüber-vorher-geändert-hat)

---

## 1. Überblick: was es jetzt gibt

| Funktion | Programm | Neu/verbessert |
|---|---|---|
| Messen mit **833 Messungen pro Sekunde** statt 20, volle 16-Bit-Auflösung, ohne Verluste | Board: `code.py` (Firmware v3) | neu |
| **Gyro-Kalibrierung** bei jedem Messstart | `ble_empfang.py`, `imu_live.py` | neu |
| **Akkustand** in Volt und % (beim Verbinden, live, beim Beenden) | alle | neu |
| **Achsentest**: zeigt live, welche Sensorachse nach oben zeigt | `ble_empfang.py --achsentest` | neu |
| **Live-3D-Ansicht** mit Lage *und* Position, mitwachsender Raum, Aufnahme nebenbei | `imu_live.py` | neu |
| **3D-Auswertung** einer Aufnahme mit Abspielen, schneller und auf hohe Raten ausgelegt | `imu_3d_viewer.py` | verbessert |
| Läuft **gleich auf Mac und Windows**, eine `requirements.txt` für beide | alle | neu |
| Startdateien per Doppelklick | `*_starten.bat` / `*_starten.command` | neu |

Die Kette:

```
Board (code.py) ──Bluetooth──▶ imu_stream.py ──▶ ble_empfang.py  → CSV
                                              └─▶ imu_live.py    → Live-3D (+ CSV)
                               CSV ──────────────▶ imu_3d_viewer.py → Auswertung, 3D-Wiedergabe
```

---

## 2. Einrichten

Auf beiden Rechnern gibt es den Python-venv **`science`**:

| | Mac | Windows |
|---|---|---|
| venv-Pfad | `~/venvs/science` | `C:\venvs\science` |
| Python im venv | `~/venvs/science/bin/python` | `C:\venvs\science\Scripts\python.exe` |
| venv aktivieren | `source ~/venvs/science/bin/activate` | `C:\venvs\science\Scripts\Activate.ps1` (PowerShell) |

### Pakete installieren (einmalig, nach jedem Pull mit geänderter `requirements.txt`)

Im Ordner `Seeed Studio XIAO nRF52840 Sense`:

**Mac:**
```bash
~/venvs/science/bin/python -m pip install -r requirements.txt
```

**Windows:**
```powershell
C:\venvs\science\Scripts\python.exe -m pip install -r requirements.txt
```

Installiert werden: `numpy`, `pandas`, `scipy`, `matplotlib` (Auswertung, Grafik) und
`bleak` (Bluetooth). Auf Windows ist das schon erledigt.

### Bluetooth

- **Mac:** Beim ersten Start fragt macOS, ob das Terminal Bluetooth benutzen darf → erlauben.
  Falls nicht gefragt wird oder ein Fehler `BleakBluetoothNotAvailableError` kommt:
  *Systemeinstellungen → Datenschutz & Sicherheit → Bluetooth* → Terminal (bzw. die App,
  aus der du Python startest) einschalten.
- **Windows:** Bluetooth in den Einstellungen einschalten. Das Board **nicht** in den
  Windows-Bluetooth-Einstellungen koppeln, die Programme verbinden sich selbst.

### Startdateien auf dem Mac ausführbar machen (einmalig)

```bash
chmod +x viewer_starten.command live_starten.command
```

### Zwischen Mac und Windows wechseln

Alles läuft über Git. Die Datei `.gitattributes` im Repo sorgt dafür, dass die
Startdateien die richtigen Zeilenenden behalten (`.command` → Mac-Format, `.bat` →
Windows-Format), egal auf welchem Rechner man committet. `.gitignore` hält
Mac-Systemdateien (`.DS_Store`), Python-Cache und Office-Sperrdateien aus dem Repo.

---

## 3. Board vorbereiten (Firmware v3)

1. Board per USB-C anstecken. Es erscheint als Laufwerk **CIRCUITPY**
   (Mac: im Finder unter Orte, Windows: z. B. Laufwerk `D:`).
2. `Code auf Board/code.py` aus dem Repo auf **CIRCUITPY** kopieren, die alte Datei ersetzen.
   Das Board startet danach von selbst neu.
3. Die nötigen Bibliotheken liegen schon in `CIRCUITPY/lib` (`adafruit_ble`,
   `adafruit_bus_device`, `adafruit_register`). Fehlt mal eine:
   ```bash
   python -m pip install circup
   ```
   und danach:
   ```bash
   circup install adafruit_ble
   ```
4. USB kann danach ab, das Board läuft auf Akku weiter.

**Wichtig:** Die PC-Programme sprechen nur mit Firmware v3. Läuft noch eine alte
Firmware, meldet das Programm *„Board hat noch die alte Firmware“*.

---

## 4. Achsentest

Zeigt live, welche Achse des Sensors gerade nach oben zeigt und um welche gedreht wird.

**Mac:**
```bash
python ble_empfang.py --achsentest
```

**Windows:**
```powershell
python ble_empfang.py --achsentest
```

(Mit aktiviertem venv. Ohne Aktivierung den vollen Python-Pfad aus Kapitel 2 nehmen.)

Ausgabe z. B. `oben zeigt: -x (-9.97 m/s²)   Drehung um +z (+2.1 rad/s)`.

**Schon bestimmt** (29.10.2026): USB-Buchse nach oben → `-x`. Die USB-Buchse liegt also in
Richtung **−x** des Sensors, die Bauteilseite ist **+z**. Das ist in `imu_3d_viewer.py`
als `USB_RICHTUNG = "-x"` eingetragen und gilt für Viewer und Live-Ansicht. Nur nötig,
falls einmal ein anderes Board benutzt wird.

**Kopfüber-Einbau** (ab 19.11.2026): Der Sensor sitzt jetzt kopfüber, also mit der
Bauteilseite nach unten und um die USB-Achse (x) um 180° gedreht. In `imu_stream.py` steht
deshalb `KOPFUEBER = True`. Dadurch werden **y und z** von Beschleunigung und Gyro direkt
beim Empfang umgedreht, x bleibt unverändert. Alle Programme, Aufnahmen und der Achsentest
rechnen danach im Achsensystem des Steins, mit z nach oben. Flach liegend gilt also wie
bisher `az` ≈ +9,8. Neue CSV-Dateien enthalten die Zeile `# einbau,kopfueber …`, und der
Viewer zeichnet das Board dann mit der Bauteilseite nach unten. Ältere Aufnahmen ohne diese
Zeile bleiben unverändert. Wenn der Sensor wieder normal liegt, `KOPFUEBER = False` setzen.
Die Firmware auf dem Board ändert sich dafür nicht.

---

## 5. Messung aufnehmen: `ble_empfang.py`

```bash
python ble_empfang.py messung4.csv
```

(auf beiden Systemen gleich, im Ordner `Seeed Studio XIAO nRF52840 Sense`)

Ablauf:

1. Board **ruhig hinlegen**, USB-Buchse zeigt **von dir weg**.
2. Programm starten. Es sucht das Board (`XIAO-IMU`) und verbindet sich.
3. `Board misst: v3,odr=833,...` → das Board ist gestartet.
4. `Kalibriere Gyro, Board ruhig liegen lassen ...`: Es wartet 2 s Einschwingzeit, dann
   braucht es 1 s, in der das Board ruhig liegt. Wackelt es, wartet das Programm einfach weiter.
5. `Gyro-Offset: ... -> Aufnahme läuft`: Jetzt bewegen.
6. Eine Statuszeile zeigt laufend: Zeit, gemessene Rate, Datenrate, verlorene Proben,
   aktuelle Werte.
7. **Ctrl+C** beendet. Dann kommt eine Zusammenfassung (Beispiel):
   ```
   --- Zusammenfassung ---
   35720 Proben aufgenommen, Sensorrate gemessen 843.44 Hz (eingestellt 833 Hz)
   Verloren: 0 Proben (0.000 %), FIFO-Überläufe: 0
   Funk: 10.6 kB/s, 34.4 Pakete/s
   Akku: 3.95 V  ~70 %
   Gespeichert in messung4.csv
   ```

Ohne Dateinamen (`python ble_empfang.py`) wird nur angezeigt, nichts gespeichert.

Reißt die Verbindung ab, verbindet sich das Programm selbst neu und die Messung läuft
weiter. Die Lücke wird gezählt, die Zeitachse bleibt richtig.

---

## 6. Live-3D-Ansicht: `imu_live.py`

```bash
python imu_live.py
```

Mit gleichzeitiger Aufnahme:
```bash
python imu_live.py messung5.csv
```

Per Doppelklick: **Windows** `live_starten.bat`, **Mac** `live_starten.command`. Eine
Aufnahme geht dabei nur über das Terminal, mit Dateiname dahinter.

Ablauf wie bei der Aufnahme: Board ruhig hinlegen, USB von dir weg, starten, warten bis
oben *„läuft“* steht und das Board erscheint.

### Was man sieht

- **Links, 3D:** das Board in Lage **und** Position. Die Kamera sitzt hinter dem Board und
  schaut in Richtung USB-Buchse, so wie du davor sitzt: links ist links, vorne ist vorne.
  Dazu:
  - orange: der **Weg** der letzten 2 Minuten
  - gepunktet: Lot zum Boden (hilft, die Höhe abzuschätzen)
  - rot/grün/blau: die Sensorachsen x/y/z
- **Der Raum wächst mit:** Er startet bei ±5 cm. Bewegst du dich weiter weg, wird er
  größer (höchstens ±1 m, danach wandert er mit dem Board). Er richtet sich nach dem Weg
  der letzten 15 s und schrumpft wieder, wenn du still hältst. Ist der Raum groß, wird das
  Board vergrößert gezeichnet, sonst wäre es nur ein Punkt (steht oben dabei, z. B.
  „Board 3.4x vergrößert“).
- **Rechts:** die letzten 5 s von Beschleunigung, Drehrate, Lage (Rollen/Nicken/Gieren)
  und Position.
- **Oben links:** Status, Winkel, Position in cm, Ruhe/Bewegung, Raumgröße, empfangene
  Proben pro Sekunde, Verluste, Akku.

### Tasten

| Taste | Wirkung |
|---|---|
| `v` | Kamera zurück hinter das Board |
| `n` | **Neuer Nullpunkt**: Board in die Mitte, Weg löschen, Raum klein, „vorne“ = wohin die USB-Buchse jetzt zeigt |
| `w` | Weg ein/aus |
| Leertaste | Anzeige einfrieren / weiter (Messung und Aufnahme laufen weiter) |
| Maus ziehen | Ansicht drehen |
| Fenster schließen | Beenden, Zusammenfassung mit Akkustand im Terminal |

### Wie genau ist die Position?

Die Position wird aus der Beschleunigung berechnet. Dafür wird sie zweimal integriert,
und kleine Fehler wachsen dabei schnell. Deshalb gibt es drei Mechanismen:

- **Ruhe-Korrektur:** Sobald das Board kurz still ist (0,3 s), muss die Geschwindigkeit 0
  sein. Der Rest-Fehler wird über die ganze vorherige Bewegung herausgerechnet, auch
  rückwirkend am gezeichneten Weg. Während einer Bewegung kann die Position kurz
  danebenliegen und springt beim Anhalten an die richtige Stelle.
- **Lange Bewegung ohne Pause (> 4 s):** Die Position wird begrenzt, sie zeigt weiter das
  Hin und Her, läuft aber nicht mehr weg. Oben steht dann *„lange Bewegung: Position
  begrenzt, kurz still halten“*.
- **Gyro-Nachführung:** In jeder Ruhephase wird das Gyro nachkalibriert, damit sich das
  Board in Ruhe nicht langsam weiterdreht.

Getestet mit simulierten Bewegungen (mit den am Board gemessenen Sensorfehlern) und mit
echten Aufnahmen:

| Bewegung | Ergebnis |
|---|---|
| zügig 30 cm, dann still | ~29,5 cm |
| 20 cm nach oben | ~20,2 cm |
| 90° drehen, USB 45° anheben | exakt 90° / 45° |
| 3 s in der Hand gehalten | ~1 cm Drift |
| langsam 20 cm in 3 s | ~15 cm |
| echte Aufnahme, 80 s viel in der Hand bewegt | Position bleibt unter 1 m, kein Drehen in Ruhe |

**Am genauesten:** zügig bewegen und zwischendurch kurz still halten oder ablegen.

---

## 7. Messung auswerten: `imu_3d_viewer.py`

```bash
python imu_3d_viewer.py messung4.csv
```

Per Doppelklick: **Windows** `viewer_starten.bat`, **Mac** `viewer_starten.command`.
Ohne Dateiname nimmt der Viewer `messungpe_1.csv`.

Öffnet zwei Fenster:

1. **Übersicht:** Beschleunigung, Drehrate, Lage, Beschleunigung ohne Schwerkraft,
   Position, Ruhephasen grau hinterlegt.
2. **3D-Wiedergabe** mit Zeitreihen und Cursor rechts.

Bedienung im 3D-Fenster:

| Taste/Knopf | Wirkung |
|---|---|
| Leertaste / ▶❚❚ | Play / Pause |
| ← / → | einen Messpunkt zurück / vor |
| `r` / ◀◀ | rückwärts abspielen |
| Pos1 / Ende | an den Anfang / ans Ende |
| `v` | Kamera zurück in die Startansicht |
| Regler *Tempo* | Abspielgeschwindigkeit 0,1× bis 4× |
| Häkchen | Weg zeichnen, Spur der USB-Spitze, Position verwenden |

Optionen:

| Option | Wirkung |
|---|---|
| `--weg roh` | Position ohne Hochpass. Zeigt, wohin das Board *insgesamt* gewandert ist. Standard ist `hochpass`, der nur das Hin und Her zeigt, dafür ohne Drift |
| `--speichern` | Übersichtsplot zusätzlich als PNG neben der CSV speichern |
| `--gyro-einheit deg` | nur für fremde CSVs mit Gyro in °/s |

Neu im Viewer:

- liest das neue CSV-Format und nimmt die gemessene Sensorrate für die Zeitachse
- meldet verlorene Proben
- liest weiter alle alten CSVs (v1 und v2)
- Zeitfenster sind in Sekunden statt in Messpunkten (funktioniert bei 20 Hz wie bei 833 Hz)
- der Lagefilter rechnet etwa **33× schneller** bei identischem Ergebnis
- das Abspielen ist durch Blitting etwa **5× flüssiger** (32 statt 147 ms pro Bild)

---

## 8. Optionen: Rate und Messbereiche

Gelten für `ble_empfang.py` und `imu_live.py`:

| Option | Werte | Standard | Bedeutung |
|---|---|---|---|
| `--rate` | 12, 26, 52, 104, 208, 416, 833, 1666 | **833** | Messungen pro Sekunde |
| `--acc-bereich` | 2, 4, 8, 16 | **16** | Messbereich Beschleunigung in ±g |
| `--gyro-bereich` | 250, 500, 1000, 2000 | **2000** | Messbereich Drehrate in ±°/s |
| `--ohne-kalibrierung` | | aus | Gyro nicht kalibrieren (nur `ble_empfang.py`) |

Beispiele:
- Feinere Auflösung für ruhige Bewegungen: `python ble_empfang.py m.csv --acc-bereich 4 --gyro-bereich 500`
- Mac mit Lücken-Meldungen: `python imu_live.py --rate 416`

**Hinweise:**
- **833 Hz ist die höchste Rate ohne Verluste.** Bei 1666 Hz kommen nur etwa 78 % an, weil
  der Funk nicht mehr schafft. Der Rest wird zu Lücken, die Zeitachse stimmt trotzdem.
- **Kleinerer Messbereich = feinere Auflösung, aber früheres Übersteuern.** Liegt ein Wert
  am Bereichsende an, meldet die Zusammenfassung `!! Übersteuert auf gx, ...`. Dann einen
  größeren Bereich wählen.

| ±g | Auflösung | ±°/s | Auflösung |
|---|---|---|---|
| 2 | 0,0006 m/s² | 250 | 0,00015 rad/s |
| 4 | 0,0012 m/s² | 500 | 0,0003 rad/s |
| 8 | 0,0024 m/s² | 1000 | 0,0006 rad/s |
| 16 | 0,0048 m/s² | 2000 | 0,0012 rad/s |

---

## 9. Das CSV-Format

```
# board,v3,odr=833,g=16,dps=2000,paket=509,proben=41,intervall=7.5,fifo_burst=True
# gyro_offset_rad_s,0.01698,-0.04065,0.01024
t_s,idx,ax,ay,az,gx,gy,gz
0.000000,2636,-1.07198,-3.27338,9.39901,-0.000636,0.000557,0.003458
...
# odr_gemessen_hz,843.4678
# verloren,0
```

| Spalte | Bedeutung |
|---|---|
| `t_s` | Zeit in s seit Aufnahmebeginn |
| `idx` | Nummer der Messung (vom Sensor). Springt sie, fehlen Messungen |
| `ax, ay, az` | Beschleunigung in m/s², Achsen des Sensors (in Ruhe flach: `az` ≈ +9,8) |
| `gx, gy, gz` | Drehrate in rad/s, Gyro-Offset schon abgezogen |
| `#`-Zeilen | Einstellungen, Offset, gemessene Rate. Pandas überspringt sie mit `pd.read_csv(datei, comment="#")` |

Die Zeitachse rechnet der Viewer aus `idx` und `odr_gemessen_hz` neu aus, das ist genauer
als `t_s`. Der Sensor läuft real mit ~843 Hz statt der eingestellten 833 Hz.

In Excel öffnen geht auch: Kommentarzeilen ignorieren bzw. ab Zeile 3 importieren,
Trennzeichen Komma, Dezimalzeichen Punkt.

---

## 10. Akkuanzeige

- Das Board meldet alle 10 s die Akkuspannung.
- `ble_empfang.py` zeigt sie beim Beenden, `imu_live.py` laufend oben links und beim Beenden.
- Prozent kommen aus einer typischen LiPo-Kennlinie (250-mAh-Akku). Das ist nur ein
  Richtwert, zwischen 3,7 und 3,9 V ist die Kurve sehr flach.
- Hängt USB dran, lädt der Akku, und der Wert liegt zu hoch (wird dazugeschrieben). Steht
  über 4,3 V da, ist wahrscheinlich kein Akku angeschlossen.

| Spannung | ungefähr |
|---|---|
| 4,20 V | 100 % (voll) |
| 3,95 V | 70 % |
| 3,84 V | 50 % |
| 3,73 V | 20 % |
| 3,61 V | 5 %, bald laden |

---

## 11. Fehlersuche

| Meldung / Problem | Ursache | Lösung |
|---|---|---|
| `Suche nach XIAO-IMU ...` hört nicht auf | Board aus, Akku leer, außer Reichweite, oder noch mit einem anderen Programm verbunden | Board an USB/Akku prüfen, andere Programme (z. B. zweites Terminal) schließen |
| `Bluetooth am PC ist aus ...` | Bluetooth am Rechner ausgeschaltet | einschalten, das Programm verbindet sich dann von selbst |
| `Board hat noch die alte Firmware` | `code.py` auf dem Board ist alt | Kapitel 3 |
| bleibt bei `Kalibriere Gyro ...` hängen | Board liegt nicht ruhig (auch Tischvibrationen) | Board ruhig ablegen |
| `!! Funk kam nicht hinterher, ... Proben fehlen` | Funk zu langsam (Mac, große Entfernung, Störungen) | näher ran oder `--rate 416` |
| `!! Übersteuert auf ...` | Bewegung zu heftig für den Messbereich | größeren `--acc-bereich` / `--gyro-bereich` |
| Mac: `BleakBluetoothNotAvailableError` | Terminal darf kein Bluetooth | Kapitel 2, Bluetooth-Freigabe |
| Mac: `permission denied` bei `.command` | nicht ausführbar | `chmod +x *.command` |
| Live-Ansicht: Board dreht sich in Ruhe langsam | Gyro schwingt noch ein | ein paar Sekunden ruhig lassen, wird nachgeführt. Sonst `n` |
| Live-Ansicht: Position liegt daneben | lange in der Hand bewegt | kurz still halten oder `n` drücken |
| Board reagiert gar nicht mehr | z. B. Akku leer | per USB anstecken. Die USB-Konsole (seriell, 115200 Baud) zeigt Fehlermeldungen |

---

## 12. Grenzen

- **833 Hz ist das Maximum ohne Verluste**, begrenzt durch Bluetooth (~15 kB/s netto).
- **Mac ist noch nicht mit Firmware v3 getestet.** macOS erlaubt oft nur ein langsameres
  Verbindungsintervall (15 statt 7,5 ms). Falls dort Lücken gemeldet werden: `--rate 416`.
- **Position** aus einem Beschleunigungssensor ist grundsätzlich nur über kurze Strecken
  mit Pausen genau (Kapitel 6). Sehr langsame Bewegungen sieht er kaum.
- **Gieren** (Drehung um die Senkrechte) ist nur relativ zum Start bekannt, weil kein
  Kompass verbaut ist.
- **Die Prozentangabe des Akkus** ist nur ein Richtwert.

---

## 13. Alle Dateien im Überblick

| Datei | Wofür |
|---|---|
| `Code auf Board/code.py` | Firmware v3, kommt auf CIRCUITPY |
| `Code auf Board/code_erklaert.md` | Zeile-für-Zeile-Erklärung der Firmware |
| `imu_stream.py` | Bluetooth-Empfang, Protokoll, Zeitachse, Kalibrierung, CSV-Schreiben, Akku-Text. Von den anderen Programmen benutzt |
| `ble_empfang.py` | Aufnahme als CSV, Achsentest |
| `imu_live.py` | Live-3D-Ansicht mit Position, optional Aufnahme |
| `imu_3d_viewer.py` | Auswertung und 3D-Wiedergabe einer CSV |
| `live_starten.bat` / `.command` | Live-Ansicht per Doppelklick (Windows / Mac) |
| `viewer_starten.bat` / `.command` | Viewer per Doppelklick (Windows / Mac) |
| `requirements.txt` | Python-Pakete für beide Rechner |
| `Board.md` | Hardware, Akku anschließen und laden |
| `ANLEITUNG.md` | diese Datei |
| `../.gitattributes`, `../.gitignore` | Zeilenenden und ausgeschlossene Dateien für Mac/Windows |

---

## 14. Was sich gegenüber vorher geändert hat

| | vorher | jetzt |
|---|---|---|
| Messungen pro Sekunde | 18–20 | **843** |
| Auflösung | auf 2 Nachkommastellen gerundet | rohe 16 Bit vom Sensor |
| Gyro-Messbereich | ±250 °/s, übersteuerte bei schnellen Drehungen | ±2000 °/s, wählbar |
| Zeitachse | Empfangszeit am PC, geschätzt | Sensortakt, echte Rate gegen Board-Uhr gemessen |
| Verlorene Daten | nicht erkennbar | gezählt, Zeitachse bleibt richtig |
| Gyro-Kalibrierung | keine | bei jedem Start + live in jeder Ruhephase |
| Akkuanzeige | keine | Volt und %, live und beim Beenden |
| Live-Ansicht | keine | Lage + Position, mitwachsender Raum, Aufnahme nebenbei |
| Viewer-Abspielen | ~7 Bilder/s | ~30 Bilder/s |
| Mac/Windows | Startdatei mit festem Mac-Pfad | beide Systeme, gemeinsame `requirements.txt`, Startdateien für beide |
| Verbindungsabbruch | Messung verloren | verbindet neu und misst weiter |
