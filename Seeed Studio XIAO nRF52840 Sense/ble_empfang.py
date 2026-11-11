"""Empfängt die IMU-Daten vom XIAO per Bluetooth (Firmware v3) und speichert sie als CSV.

    python ble_empfang.py                      # nur anzeigen
    python ble_empfang.py messung1.csv         # anzeigen + speichern (833 Hz)
    python ble_empfang.py messung1.csv --rate 1666 --acc-bereich 8
    python ble_empfang.py --achsentest         # live anzeigen, welche Achse wohin zeigt

Ablauf: Verbinden, dann kalibriert der PC das Gyro (Board ca. 1 s ruhig liegen
lassen), erst danach beginnt die Aufnahme. Der Offset steht als Kommentarzeile
(#) in der CSV. Beenden mit Ctrl+C, dann kommt eine Zusammenfassung mit Akkustand.

Läuft auf Mac (CoreBluetooth) und Windows (WinRT). Das Board in Windows NICHT
koppeln, bleak verbindet sich direkt.
"""
import argparse
import asyncio
import time

import numpy as np

from imu_stream import ACC_BEREICHE, GYRO_BEREICHE, RATEN, CsvSchreiber, ImuStrom, akku_text

ACHSEN = ["x", "y", "z"]


def achsen_text(acc, gyr):
    """Welche Sensorachse zeigt nach oben, um welche wird gerade gedreht."""
    i = int(np.argmax(np.abs(acc)))
    text = f"oben zeigt: {'+' if acc[i] > 0 else '-'}{ACHSEN[i]} ({acc[i]:+6.2f} m/s²)"
    j = int(np.argmax(np.abs(gyr)))
    if abs(gyr[j]) > 1.0:
        text += f"   Drehung um {'+' if gyr[j] > 0 else '-'}{ACHSEN[j]} ({gyr[j]:+5.1f} rad/s)"
    return text


STATUS_TEXTE = {
    "suche": "Suche nach {} ...",
    "nicht_gefunden": "Nicht gefunden (Board an? Akku geladen?), neuer Versuch.",
    "alte_firmware": "Board hat noch die alte Firmware: neuen 'Code auf Board/code.py' aufspielen.",
    "getrennt": "Verbindung verloren, verbinde neu ...",
    "nicht_gestartet": "Board war zwischendurch aus, Messung läuft weiter (Lücke in der Zeitachse).",
    "verbindungsfehler": "Verbindungsfehler ({}), versuche neu ...",
    "bluetooth_aus": "Bluetooth am PC ist aus oder nicht verfügbar, bitte einschalten ({})",
}


async def main(args):
    datei = CsvSchreiber(args.csv) if args.csv else None
    letzter = {}

    def status(text):
        art, _, rest = text.partition(",")
        if art in STATUS_TEXTE:
            print("\n" + STATUS_TEXTE[art].format(rest), flush=True)
        elif art == "verbunden":
            print(f"\nVerbunden ({rest})")
        elif art == "weiter":
            print(f"Messung läuft weiter: {rest}")
        elif art == "start":
            print(f"Board misst: {rest}")
            if not args.ohne_kalibrierung:
                print("Kalibriere Gyro, Board ruhig liegen lassen ...")
            if datei:
                datei.kommentar(f"board,{rest}")
        elif art == "gyro_offset_rad_s":
            print(f"Gyro-Offset: {rest} rad/s -> Aufnahme läuft")
            if datei:
                datei.kommentar(text)
        elif art == "ueberlauf":
            print(f"\n!! Funk kam nicht hinterher, {rest} Proben fehlen (Zeitachse stimmt trotzdem). "
                  f"Passiert das oft: kleinere --rate wählen.")
        else:
            print(f"\n{text}")

    def daten(block):
        letzter["block"] = block
        if datei:
            datei.block(block)

    strom = ImuStrom(odr=args.rate, acc_g=args.acc_bereich, gyro_dps=args.gyro_bereich,
                     kalibrieren=not args.ohne_kalibrierung, on_daten=daten, on_status=status)

    async def anzeige():
        while True:
            await asyncio.sleep(0.1 if args.achsentest else 0.5)
            b = letzter.get("block")
            if b is None:
                continue
            if args.achsentest:
                zeile = achsen_text(b.acc.mean(axis=0), b.gyr.mean(axis=0))
            else:
                bps, pps = strom.daten_rate()
                a, g = b.acc[-1], b.gyr[-1]
                zeile = (f"t={b.t[-1]:7.2f} s  {strom.zeit.odr:6.1f} Hz  {bps / 1000:5.1f} kB/s  "
                         f"{pps:4.1f} Pakete/s  verloren {strom.verloren}  "
                         f"a=({a[0]:+6.2f},{a[1]:+6.2f},{a[2]:+6.2f})  g=({g[0]:+5.2f},{g[1]:+5.2f},{g[2]:+5.2f})")
            print("\r" + zeile.ljust(130), end="", flush=True)

    t0 = time.monotonic()
    aufgabe = asyncio.ensure_future(anzeige())
    try:
        await strom.laufen()
    finally:
        aufgabe.cancel()
        dauer = time.monotonic() - t0
        print("\n\n--- Zusammenfassung ---")
        if strom.proben:
            print(f"{strom.proben} Proben aufgenommen, Sensorrate gemessen {strom.zeit.odr:.2f} Hz "
                  f"(eingestellt {args.rate} Hz)")
            print(f"Verloren: {strom.verloren} Proben ({100 * strom.verloren / (strom.proben + strom.verloren):.3f} %), "
                  f"FIFO-Überläufe: {strom.ueberlaeufe}")
            print(f"Funk: {strom.bytes / dauer / 1000:.1f} kB/s, {strom.pakete / dauer:.1f} Pakete/s")
            if strom.uebersteuert:
                print(f"!! Übersteuert auf {', '.join(strom.uebersteuert)}: größeren Messbereich wählen")
        print(akku_text(*strom.akku) if strom.akku else "Akku: keine Meldung vom Board")
        if datei:
            datei.schliessen(strom)
            print(f"Gespeichert in {args.csv}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", nargs="?", help="CSV-Datei zum Speichern (ohne: nur anzeigen)")
    parser.add_argument("--rate", type=int, choices=RATEN, default=833,
                        help="Abtastrate in Hz (Standard 833 = höchste Rate ohne Verluste; "
                             "1666 geht, aber der Funk schafft nur ~78%%, Rest wird zu Lücken)")
    parser.add_argument("--acc-bereich", type=int, choices=ACC_BEREICHE, default=16,
                        help="Messbereich Beschleunigung in ±g (Standard 16, kleiner = feiner)")
    parser.add_argument("--gyro-bereich", type=int, choices=GYRO_BEREICHE, default=2000,
                        help="Messbereich Gyro in ±°/s (Standard 2000, kleiner = feiner)")
    parser.add_argument("--ohne-kalibrierung", action="store_true", help="Gyro beim Start nicht kalibrieren")
    parser.add_argument("--achsentest", action="store_true",
                        help="live anzeigen, welche Sensorachse nach oben zeigt (nichts speichern)")
    args = parser.parse_args()
    if args.achsentest:
        args.csv = None
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
