param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot

if (-not $Python) {
    if ($env:MYLOCALAGENT_PYTHON) {
        $Python = $env:MYLOCALAGENT_PYTHON
    } elseif (Test-Path "F:\AI\environments\streamlit\Scripts\python.exe") {
        $Python = "F:\AI\environments\streamlit\Scripts\python.exe"
    } elseif (Test-Path (Join-Path $ProjectRoot ".venv\Scripts\python.exe")) {
        $Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    } else {
        $Python = "python"
    }
}

$UvCommand = Get-Command uv -ErrorAction SilentlyContinue
if (-not $UvCommand) {
    throw "uv was not found. Install uv first, or install requirements-frameworks.txt manually."
}
$Uv = $UvCommand.Source

Write-Host "[1/3] Python environment"
Write-Host "Python: $Python"
& $Python --version
if ($LASTEXITCODE -ne 0) { throw "Python environment check failed." }

Write-Host "`n[2/3] uv"
Write-Host "uv: $Uv"
& $Uv --version
if ($LASTEXITCODE -ne 0) { throw "uv check failed." }

Write-Host "`n[3/3] Installing framework comparison dependencies..."
& $Uv pip install --python $Python --link-mode=copy "smolagents[openai]" "llama-index-core" "llama-index-llms-ollama" "llama-index-embeddings-ollama" "langgraph" "langchain-ollama"
if ($LASTEXITCODE -ne 0) { throw "Framework dependency installation failed with exit code $LASTEXITCODE." }

Write-Host "`nPASS: framework comparison dependencies installed."
