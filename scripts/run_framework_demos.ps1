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

Write-Host "[1/3] smolagents ToolCallingAgent"
& $Python -m framework_comparison.smolagents_tool_agent
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`n[2/3] LlamaIndex RAG"
& $Python -m framework_comparison.llamaindex_rag
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`n[3/3] LangGraph Workflow"
& $Python -m framework_comparison.langgraph_workflow
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`nFramework comparison complete."
