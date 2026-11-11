@echo off
rem Startet imu_3d_viewer.py mit der science-Umgebung (Windows).
rem Doppelklick im Explorer oder in der Konsole: viewer_starten.bat [messung.csv]
rem Mac-Gegenstück: viewer_starten.command
cd /d "%~dp0"
"C:\venvs\science\Scripts\python.exe" imu_3d_viewer.py %*
if errorlevel 1 pause
