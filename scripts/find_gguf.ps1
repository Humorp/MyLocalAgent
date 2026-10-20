$ErrorActionPreference = "Stop"
$Python = "F:\AI\environments\streamlit\Scripts\python.exe"
Set-Location "F:\AI\projects\MyLocalAgent"
& $Python -m tests.llama_cpp_path_test
