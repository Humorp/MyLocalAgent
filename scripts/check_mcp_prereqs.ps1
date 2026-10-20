Write-Host "=== MyLocalAgent v1.8 MCP prerequisites ===" -ForegroundColor Cyan

$python = "F:\AI\environments\streamlit\Scripts\python.exe"

Write-Host "`n[Python]" -ForegroundColor Yellow
if (Test-Path $python) {
    & $python --version
} else {
    Write-Host "Not found: $python" -ForegroundColor Red
}

Write-Host "`n[Node.js]" -ForegroundColor Yellow
try {
    node --version
} catch {
    Write-Host "node not found. Install Node.js before using the Filesystem MCP Server." -ForegroundColor Red
}

Write-Host "`n[npx]" -ForegroundColor Yellow
try {
    # 用 npx.cmd 避开 PowerShell ExecutionPolicy 对 npx.ps1 的限制。
    npx.cmd --version
} catch {
    Write-Host "npx.cmd not found. It is normally installed together with Node.js/npm." -ForegroundColor Red
}

Write-Host "`n[MCP Python SDK / HTTP dependencies]" -ForegroundColor Yellow
if (Test-Path $python) {
    & $python -c "import mcp, httpx2, uvicorn; print('mcp/httpx2/uvicorn import: OK')"
}

Write-Host "`n[Remote MCP Credential]" -ForegroundColor Yellow
if ($env:MYLOCALAGENT_REMOTE_MCP_TOKEN) {
    Write-Host "MYLOCALAGENT_REMOTE_MCP_TOKEN: set (value hidden)" -ForegroundColor Green
} else {
    Write-Host "MYLOCALAGENT_REMOTE_MCP_TOKEN: not set (only needed for the v1.8 remote demo / bearer-auth remote servers)" -ForegroundColor DarkYellow
}

Write-Host "`nDone." -ForegroundColor Cyan
