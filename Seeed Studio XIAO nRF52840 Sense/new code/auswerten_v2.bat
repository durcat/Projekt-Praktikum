@echo off
rem Startet die Auswertung, Version 2 (Windows). Doppelklick im Explorer oder in der Konsole: auswerten_v2.bat
rem Wie auswerten.bat, schreibt aber nach auswertung_v2\ und legt dazu die PDF-Berichte an.
rem   auswerten_v2.bat messung1   nur Messungen, deren Dateiname so beginnt
rem   auswerten_v2.bat --alle     alles neu auswerten
rem Mac-Gegenstück: auswerten_v2.command
cd /d "%~dp0"

rem Python-Umgebung "science": wie bisher unter C:\venvs\science, sonst im Benutzerordner.
rem Fehlt sie oder ein Paket daraus, wird das hier einmalig nachgeholt (braucht Internet).
set "UMGEBUNG=C:\venvs\science"
if not exist "%UMGEBUNG%\Scripts\python.exe" set "UMGEBUNG=%USERPROFILE%\venvs\science"
set "PYTHON=%UMGEBUNG%\Scripts\python.exe"

"%PYTHON%" -c "import importlib.util as u, sys; sys.exit(not all(map(u.find_spec, sys.argv[1:])))" numpy scipy pandas matplotlib bleak prompt_toolkit 2>nul
if not errorlevel 1 goto starten

echo Richte die Python-Umgebung %UMGEBUNG% ein, beim ersten Mal dauert das ein paar Minuten ...
if not exist "%PYTHON%" py -3 -m venv "%UMGEBUNG%" 2>nul || python -m venv "%UMGEBUNG%"
"%PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Das Einrichten hat nicht geklappt. Ist Python ab Version 3.10 installiert und das Internet da?
    pause
    exit /b 1
)

:starten
"%PYTHON%" auswerten_v2.py %*
echo.
pause
