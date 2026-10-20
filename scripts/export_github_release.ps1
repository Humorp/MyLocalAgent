param(
    [string]$Destination = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
if (-not $Destination) {
    $Destination = Join-Path (Split-Path -Parent $ProjectRoot) "MyLocalAgent_GitHub"
}

$Destination = [System.IO.Path]::GetFullPath($Destination)
Write-Host "Exporting sanitized GitHub copy to: $Destination"

if (Test-Path $Destination) {
    Remove-Item $Destination -Recurse -Force
}
New-Item -ItemType Directory -Path $Destination | Out-Null

$ExcludeDirs = @(
    ".git", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache",
    "data\logs", "data\evaluations", "data\uploads", "data\rag",
    "release", "dist", "build"
)
$ExcludeFiles = @(
    "*.pyc", "*.pyo", "*.log", "*.db", "*.sqlite", "*.sqlite3",
    ".env", "*.gguf", "*.bin", "*.safetensors"
)

$Args = @($ProjectRoot, $Destination, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NP")
foreach ($dir in $ExcludeDirs) { $Args += @("/XD", (Join-Path $ProjectRoot $dir)) }
foreach ($file in $ExcludeFiles) { $Args += @("/XF", $file) }

& robocopy @Args | Out-Null
$Code = $LASTEXITCODE
if ($Code -ge 8) { throw "robocopy failed with code $Code" }

# Recreate empty runtime-data folders for a clean repository.
foreach ($rel in @("data\logs", "data\evaluations", "data\uploads", "data\rag\sources")) {
    $path = Join-Path $Destination $rel
    New-Item -ItemType Directory -Force -Path $path | Out-Null
    New-Item -ItemType File -Force -Path (Join-Path $path ".gitkeep") | Out-Null
}

Write-Host "Done. Review the exported folder before git add/commit."
