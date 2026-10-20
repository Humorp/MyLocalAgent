MyLocalAgent Final Scripts Hotfix

Fixes Windows PowerShell 5.1 parsing problems caused by non-ASCII text in UTF-8 .ps1 files.

Replace the files under your project's scripts\ directory with the files in this hotfix.

1) Install framework demo dependencies:
   powershell -ExecutionPolicy Bypass -File ".\scripts\install_framework_demos.ps1"

2) Run the three framework demos sequentially in the SAME PowerShell window:
   powershell -ExecutionPolicy Bypass -File ".\scripts\run_framework_demos.ps1"

The runner executes smolagents, then LlamaIndex, then LangGraph. It stops if one demo fails.
