$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:OLLAMA_HOST="127.0.0.1:11439"
$env:OLLAMA_MODELS="$PSScriptRoot\models"
$env:OLLAMA_NO_CLOUD="1"
$env:OLLAMA_IGPU_ENABLE="1"
$env:OLLAMA_VULKAN="1"
if ($args -contains "cpu") { $env:OLLAMA_VULKAN="0" }
$env:PYTHONUTF8="1"
if ($args -contains "check" -or $args -contains "local-ai") {
try { $null=Invoke-RestMethod "http://127.0.0.1:11439/api/tags" -TimeoutSec 3 }
catch {
    Start-Process -FilePath "$PSScriptRoot\ollama\ollama.exe" -ArgumentList serve -WindowStyle Hidden
    Start-Sleep -Seconds 4
}
}
if ($args -contains "check") {
    & .\.venv\Scripts\python.exe check_ai.py
} else {
    & .\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false --server.fileWatcherType none
}
exit $LASTEXITCODE
