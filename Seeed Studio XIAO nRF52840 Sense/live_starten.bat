@echo off
rem Startet die Live-3D-Ansicht mit der science-Umgebung (Windows).
rem Doppelklick im Explorer oder in der Konsole: live_starten.bat [aufnahme.csv]
rem Mac-Gegenstück: live_starten.command
cd /d "%~dp0"
"C:\venvs\science\Scripts\python.exe" imu_live.py %*
if errorlevel 1 pause
