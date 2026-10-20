$ErrorActionPreference = "Stop"

$Python = "F:\AI\environments\streamlit\Scripts\python.exe"
$Project = "F:\AI\projects\MyLocalAgent"

Set-Location $Project

Write-Host "=== MyLocalAgent v1.12 Runtime Health Check ===" -ForegroundColor Cyan
& $Python -m backend.health_check

if ($LASTEXITCODE -eq 0) {
    Write-Host "Runtime Health: PASS" -ForegroundColor Green
} else {
    Write-Host "Runtime Health: ATTENTION REQUIRED" -ForegroundColor Yellow
}
