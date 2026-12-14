@echo off
cd /d "%~dp0"
wsl.exe -d Ubuntu-24.04 -- bash -lc "set -o pipefail; ~/.venvs/lsi-colab/bin/colab run --timeout 600 --gpu T4 bench200.py 2>&1 | tee >(grep --line-buffered -E '^(BATCH |SECONDS |POOL |GPU |SpeciesNet |COUNTS )' > bench200.log)"
echo Finished with code %errorlevel%
pause
