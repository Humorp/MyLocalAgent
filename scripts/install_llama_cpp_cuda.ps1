$ErrorActionPreference = "Stop"

$Python = "F:\AI\environments\streamlit\Scripts\python.exe"
$WheelIndex = "https://abetlen.github.io/llama-cpp-python/whl/cu132"

Write-Host "[1/4] Python:" $Python
& $Python --version

Write-Host "[2/4] Checking uv..."
$UvCommand = Get-Command uv -ErrorAction SilentlyContinue
if (-not $UvCommand) {
    throw "uv was not found in PATH. Install uv or run the uv command from the PowerShell where you previously used it."
}
Write-Host "uv:" $UvCommand.Source
& uv --version

Write-Host "[3/4] Installing CUDA-enabled llama-cpp-python (cu132) with uv..."
# This environment was created/managed by uv and may intentionally have no pip module.
# Install directly into the target interpreter instead of calling `python -m pip`.
& uv pip install `
    --python $Python `
    --upgrade `
    llama-cpp-python `
    --extra-index-url $WheelIndex

Write-Host "[4/4] Import check..."
& $Python -c "from llama_cpp import Llama; import llama_cpp; print('PASS: llama-cpp-python', getattr(llama_cpp, '__version__', 'installed'))"

Write-Host "Done."
