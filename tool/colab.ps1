$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
wsl.exe -d Ubuntu-24.04 -- bash -lc 'exec ~/.venvs/lsi-colab/bin/colab run --timeout 600 --gpu T4 colab_check.py'
exit $LASTEXITCODE
