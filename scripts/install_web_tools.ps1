$ErrorActionPreference = "Stop"

$Python = "F:\AI\environments\streamlit\Scripts\python.exe"

Write-Host "[1/3] Python: $Python"
& $Python --version

Write-Host "[2/3] Installing Web Search / Browser dependencies with uv..."
$Uv = (Get-Command uv -ErrorAction Stop).Source
Write-Host "uv: $Uv"

& $Uv pip install `
    --python $Python `
    --upgrade `
    --link-mode=copy `
    "ddgs>=9" `
    "beautifulsoup4>=4.13" `
    "requests>=2.32"

if ($LASTEXITCODE -ne 0) {
    throw "Web tool dependency installation failed."
}

Write-Host "[3/3] Import check..."
& $Python -c "from ddgs import DDGS; from bs4 import BeautifulSoup; import requests; print('PASS: ddgs + beautifulsoup4 + requests')"

if ($LASTEXITCODE -ne 0) {
    throw "Web tool import check failed."
}

Write-Host "Done."
