$ErrorActionPreference = "Stop"

$ProjectRoot = "F:\AI\projects\MyLocalAgent"
$Python = "F:\AI\environments\streamlit\Scripts\python.exe"

Set-Location $ProjectRoot

Write-Host "=== MyLocalAgent v2.4 Agent Evaluation ==="
Write-Host "Project: $ProjectRoot"
Write-Host "Python : $Python"
Write-Host ""

& $Python -m tests.evaluation_live_test --suite core
