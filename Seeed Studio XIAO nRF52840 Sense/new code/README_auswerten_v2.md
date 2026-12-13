# Auswertung, Version 2: Berichte mit Erklärungen

Stand 09.12.2026. Neu angelegt neben der bisherigen Auswertung. `auswerten.py`, `README.md`,
`stein.py`, die Startdateien und die alten Ergebnisse in `auswertung/` sind **unverändert**. Wer
die alte Version will, startet weiter `auswerten.command` / `auswerten.bat`.

## Was neu ist

| Datei | Was | Warum |
|---|---|---|
| `auswerten_v2.py` | rechnet genau wie `auswerten.py`, ordnet die Bilder neu an und schreibt dazu PDF-Berichte | die Bilder allein sagten zu wenig, und es war unklar, warum die Messungen nicht übereinstimmen |
| `bericht.py` | setzt die PDF-Berichte und enthält alle Erklärtexte und automatischen Prüfungen | Texte getrennt vom Rechnen, damit man sie leicht ändern kann |
| `auswerten_v2.command` / `auswerten_v2.bat` | Startdateien für Version 2 (Mac / Windows) | die alten Startdateien bleiben, wie sie sind |
| `auswertung_v2/` | entsteht beim ersten Start, alle Ergebnisse von Version 2 | die alten Ergebnisse in `auswertung/` werden nicht überschrieben |

Es braucht **kein neues Paket** und kein LaTeX. Die Berichte werden mit matplotlib gesetzt, das
ohnehin installiert ist.

## Benutzen

Genau wie bisher, nur mit `_v2`:

```bash
./auswerten_v2.command            # nur neue oder geänderte Messungen
./auswerten_v2.command messung1   # nur Messungen, deren Dateiname so beginnt
./auswerten_v2.command --alle     # alles neu auswerten
```

Beim ersten Start gibt es `auswertung_v2/` noch nicht, dann wird jede Messung ausgewertet
(etwa 10 bis 20 s pro Messung).

## Was herauskommt

Pro Messung in `auswertung_v2/<messung>/`:

- **`0_bericht.pdf`**, der neue Bericht:
  - Seite 1: Ergebnis auf einen Blick (Umkehrzeit, Vorhersagen, K, Energieverlust, Stein) und
    alle automatischen Prüfungen als Ampel: grün passt, gelb auffällig, rot stark abweichend oder
    gestört (z. B. Eingriff von außen), blau Hinweis. Die Zahl in Klammern ist das Bild, in dem
    man es sieht.
  - Pro Bild eine Seite: das Bild, dann **was es zeigt**, **was man physikalisch erwartet**, **was
    es bedeutet, wenn die Messung davon abweicht**, und **was in dieser Messung herauskommt**.
  - Am Ende: **warum Messung und Modell nicht übereinstimmen**, aufgeteilt in Nichtlinearität
    (K hängt von der Amplitude ab), Verluste, Anfangsschwingung, Rollbedingung und Modell des
    Steins, jeweils mit den Zahlen dieser Messung.
- `1_rohdaten.png` … `8_position.png` (und PDF), dieselben acht Bilder wie bisher, neu angeordnet.
- `ergebnis.txt`, `ergebnis.json` wie bisher, mit ein paar neuen Zahlen.

Über alle Messungen in `auswertung_v2/`:

- **`gesamtbericht.pdf`**: Tabelle aller Messungen, die wichtigsten Aussagen, warum die
  Umkehrzeiten von Wurf zu Wurf verschieden sind und warum sie länger sind als vorhergesagt,
  welche Messungen gestört sind, und was für die nächsten Messungen hilft.
- `umkehrzeiten.png` (neu gestaltet) und `abweichungen.png` (neu).
- `zusammenfassung.csv` wie bisher, mit zusätzlichen Spalten.

## Was an den Bildern anders ist

- Eine Titelzeile statt fünf. Die Angaben zur Messung und zum Stein stehen klein unten.
- Jedes Teilbild hat eine Überschrift mit Buchstaben (a), (b), (c), auf die sich der Bericht
  bezieht.
- Legenden stehen über den Bildern statt auf den Messwerten.
- Die Zeitachse zeigt nur die Zeit, in der sich der Stein bewegt (Bild 1 zeigt weiter alles).
- Was nicht dieselbe x-Achse hat, steht nebeneinander statt untereinander (Bild 4, 7, 8).
- In Bild 3 ersetzt ein Balkenvergleich der Umkehrzeiten (gemessen, Fit, Simulation, Gl. 44 mit
  K(Amplitude), Gl. 46′) den Textblock.
- Bild 4 zeigt zusätzlich die Gerade mit Achsenabschnitt (Reibmoment) und das effektive K.

## Neue Zahlen

| Größe | Bedeutung |
|---|---|
| Gl. (44) mit K(Amplitude) | Umkehrzeit aus dem gemittelten Spinmodell, aber mit dem K, das zur jeweiligen Schwingungsamplitude gehört. Ohne Verluste. Liegt es nahe an der Simulation, erklärt die Nichtlinearität den Unterschied zu Gl. (46′) |
| effektives K | das K, mit dem Gl. (46′) die gemessene Umkehrzeit ergäbe: ln[(1+√p)²/(1−p)] / (\|n₀\| Δt_r) |
| Energieverlust bis zur Umkehr | wie viel der Energie beim Loslassen bis t_r weg ist |
| Reibmoment τ_R und Dämpfung δ | aus der Energiebilanz dE/dt = −τ_R\|n\| − 2δE₀ bis zur Umkehr: wie viel Energie über Reibung am Spin und wie viel über die Dämpfung der Schwingung verloren geht |
| Reibmoment aus Gl. (41) | Achsenabschnitt der Geraden I₃ dn/dt gegen E₀ |
| Reibmoment aus dem Spinabfall | bei Messungen ohne Umkehr aus dem gleichmäßigen Abfall des Spins |
| Eingriff von außen | wie viel schneller sich der Spin ändert, als es die Energie des Steins ohne äußere Kraft erlaubt (\|I₃ dn/dt\| ≤ \|K\|max E). Über 2,5: rot |
| erwartetes Wachstum | γ = ½ \|K\| n̄ der treibenden Schwingung ohne Verluste, zum Vergleich mit dem gemessenen γ |

## Grenzen der Prüfungen

Die Schwellen der Ampel sind an den Messungen vom 26.11.2026 geprüft (alle ungestörten Würfe
bleiben bei „Eingriff“ unter 1,5, die gestörte probemessung4 liegt bei etwa 6). Sie stehen in
`bericht.py` in der Funktion `pruefungen` und lassen sich dort anpassen. Die Haftreibung μ = 0,3
ist weiterhin nur angenommen (`REIBUNG_ANGENOMMEN` in `auswerten_v2.py`).
