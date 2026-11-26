#!/bin/zsh
# Startet die Live-3D-Ansicht mit der science-Umgebung (Mac).
# Doppelklick im Finder oder im Terminal: ./live_starten.command [aufnahme.csv]
# Windows-Gegenstück: live_starten.bat
cd "${0:A:h}"
exec "$HOME/venvs/science/bin/python" imu_live.py "$@"
