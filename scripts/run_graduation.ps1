param(
    [switch]$Full,
    [switch]$Judge,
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

Write-Host "=== MyLocalAgent Graduation ==="
Write-Host "Python: $Python"

Write-Host "`n[1/3] Finalization smoke test"
& $Python -m tests.finalization_smoke_test
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`n[2/3] Graduation core benchmark"
$EvalArgs = @("-m", "tests.evaluation_live_test", "--suite", "graduation_core")
if ($Judge) { $EvalArgs += "--judge" }
& $Python @EvalArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($Full) {
    Write-Host "`nPreparing RAG fixture..."
    & $Python scripts\prepare_graduation_rag.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "`n[3/3] Full-stack graduation benchmark"
    $FullArgs = @("-m", "tests.evaluation_live_test", "--suite", "graduation_all")
    if ($Judge) { $FullArgs += "--judge" }
    & $Python @FullArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "`n[3/3] Full-stack benchmark skipped. Use -Full when Web + MCP + RAG are ready."
}

Write-Host "`n=== Graduation run complete ==="
