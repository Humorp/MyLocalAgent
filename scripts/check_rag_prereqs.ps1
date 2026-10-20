Write-Host "=== MyLocalAgent v1.9 RAG prerequisites ==="
Write-Host ""

Write-Host "[1/3] Ollama"
try {
    $ollamaVersion = ollama --version
    Write-Host "PASS: $ollamaVersion"
} catch {
    Write-Host "FAIL: ollama command was not found."
    exit 1
}

Write-Host ""
Write-Host "[2/3] Embedding model"
$models = ollama list | Out-String
if ($models -match "qwen3-embedding:0.6b") {
    Write-Host "PASS: qwen3-embedding:0.6b is installed"
} else {
    Write-Host "MISSING: qwen3-embedding:0.6b"
    Write-Host "Run: ollama pull qwen3-embedding:0.6b"
}

Write-Host ""
Write-Host "[3/3] Optional PDF support"
& "F:\AI\environments\streamlit\Scripts\python.exe" -c "import pypdf; print('PASS: pypdf installed')"
if ($LASTEXITCODE -ne 0) {
    Write-Host "PDF support is not installed. TXT/MD/CSV RAG still works."
    Write-Host "Run: uv pip install --python F:\AI\environments\streamlit\Scripts\python.exe pypdf"
}
