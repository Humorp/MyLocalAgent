$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = "F:\AI\environments\streamlit\Scripts\python.exe"
$TokenName = "MYLOCALAGENT_REMOTE_MCP_TOKEN"

if (-not (Test-Path $Python)) {
    Write-Host "Python not found: $Python" -ForegroundColor Red
    exit 1
}

if (-not $env:MYLOCALAGENT_REMOTE_MCP_TOKEN) {
    Write-Host "Missing environment variable: $TokenName" -ForegroundColor Yellow
    Write-Host 'Example (current PowerShell only):' -ForegroundColor Cyan
    Write-Host '$env:MYLOCALAGENT_REMOTE_MCP_TOKEN="your-long-random-dev-token"'
    exit 1
}

Write-Host "Starting Remote MCP demo on http://127.0.0.1:8765/mcp" -ForegroundColor Green
Write-Host "Credential is read from $TokenName (value is not printed)." -ForegroundColor DarkGray

& $Python "$ProjectRoot\mcp_servers\remote_demo_server.py" --port 8765
