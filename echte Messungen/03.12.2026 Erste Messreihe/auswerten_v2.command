#!/bin/zsh
# Startet die Auswertung, Version 2 (Mac). Doppelklick im Finder oder im Terminal: ./auswerten_v2.command
# Wie auswerten.command, schreibt aber nach auswertung_v2/ und legt dazu die PDF-Berichte an.
#   ./auswerten_v2.command               nur neue oder geänderte Messungen
#   ./auswerten_v2.command messung1      nur Messungen, deren Dateiname so beginnt
#   ./auswerten_v2.command --alle        alles neu auswerten
# Windows-Gegenstück: auswerten_v2.bat

cd "${0:A:h}"   # in den Ordner dieser Datei wechseln, dann stimmen alle relativen Pfade

# Gleiche Python-Umgebung wie beim Messen, siehe messen.command
umgebung="$HOME/venvs/science"
python="$umgebung/bin/python"
pakete=(numpy scipy pandas matplotlib bleak prompt_toolkit)

if ! "$python" -c "import importlib.util as u, sys; sys.exit(not all(map(u.find_spec, sys.argv[1:])))" $pakete 2>/dev/null; then
    echo "Richte die Python-Umgebung $umgebung ein, beim ersten Mal dauert das ein paar Minuten ..."
    if [[ ! -x "$python" ]]; then
        # irgendein Python ab Version 3.10 nehmen, um die Umgebung anzulegen
        for kandidat in python3.13 python3.12 python3.11 python3.10 python3; do
            if command -v $kandidat >/dev/null && $kandidat -c "import sys; sys.exit(sys.version_info < (3, 10))"; then
                $kandidat -m venv "$umgebung" && break
            fi
        done
    fi
    if ! "$python" -m pip install -r requirements.txt; then
        echo "\nDas Einrichten hat nicht geklappt. Ist Python ab Version 3.10 installiert und das Internet da?"
        exit 1
    fi
fi

exec "$python" auswerten_v2.py "$@"
