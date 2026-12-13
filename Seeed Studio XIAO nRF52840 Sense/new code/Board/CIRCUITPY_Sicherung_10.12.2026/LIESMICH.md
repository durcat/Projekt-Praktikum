# Sicherung des Board-Laufwerks CIRCUITPY (10.12.2026)

Vollständige Kopie von allem, was auf dem alten Board lag, bevor es ersetzt wurde. Am alten Board war das Lötpad BAT+ abgerissen,
deshalb lief es nur noch über USB.

| Datei / Ordner | Was |
|---|---|
| `code.py` | das Programm auf dem Board, identisch mit `../code.py` (Stand 26.11.2026) |
| `lib/` | die Bibliotheken: adafruit_ble, adafruit_bus_device, adafruit_lsm6ds, adafruit_register |
| `boot_out.txt` | Version: Adafruit CircuitPython 10.3.1, Board Seeed XIAO nRF52840 Sense |
| `settings.toml` | leer |
| `sd/placeholder.txt` | Platzhalter, den CircuitPython selbst anlegt |

## Auf ein neues Board bringen

1. Neues Board per USB-C anstecken und Reset zweimal schnell drücken. Es erscheint ein Laufwerk `XIAO-SENSE`.
2. Die CircuitPython-Datei (.uf2) für „Seeed XIAO nRF52840 Sense“ von circuitpython.org auf dieses Laufwerk ziehen,
   am besten wieder Version 10.3.1. Das Board startet neu, dann heißt das Laufwerk `CIRCUITPY`.
3. `code.py` und den ganzen Ordner `lib` aus diesem Ordner auf `CIRCUITPY` kopieren.
4. `messen.command` starten. Das Board meldet sich per Bluetooth als „Wackelstein“.

Die Bibliotheken sind kompiliert (.mpy) und passen zu CircuitPython 10.x. Bei einer anderen Hauptversion lieber neu holen:
`circup install adafruit_ble adafruit_lsm6ds`.
