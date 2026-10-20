$ErrorActionPreference = "Stop"

$ProjectRoot = "F:\AI\projects\MyLocalAgent"
$Python = "F:\AI\environments\streamlit\Scripts\python.exe"

Set-Location $ProjectRoot

& $Python -m tests.runtime_smoke_test
& $Python -m tests.model_provider_smoke_test
