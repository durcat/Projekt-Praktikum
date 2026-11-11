#!/bin/zsh
# Startet imu_3d_viewer.py mit der science-Umgebung (Mac).
# Doppelklick im Finder oder im Terminal: ./viewer_starten.command [messung.csv]
# Windows-Gegenstück: viewer_starten.bat
cd "${0:A:h}"
exec "$HOME/venvs/science/bin/python" imu_3d_viewer.py "$@"
