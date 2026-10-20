param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

if (-not $Python) {
    if ($env:MYLOCALAGENT_PYTHON) {
        $Python = $env:MYLOCALAGENT_PYTHON
    } elseif (Test-Path "F:\AI\environments\streamlit\Scripts\python.exe") {
        $Python = "F:\AI\environments\streamlit\Scripts\python.exe"
    } elseif (Test-Path ".venv\Scripts\python.exe") {
        $Python = ".venv\Scripts\python.exe"
    } else {
        $Python = "python"
    }
}

Write-Host "=== MyLocalAgent ==="
Write-Host "Project: $ProjectRoot"
Write-Host "Python : $Python"

$Ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $Ollama) {
    Write-Warning "ollama command was not found. The default Ollama provider requires Ollama to be installed and running."
} else {
    Write-Host "Ollama: $($Ollama.Source)"
    try { ollama list | Out-Host } catch { Write-Warning $_ }
}

Write-Host "`nStarting Streamlit..."
& $Python -m streamlit run "$ProjectRoot\frontend\app.py"
