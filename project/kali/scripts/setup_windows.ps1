# UNTESTED ON WINDOWS - written but never executed (the build environment was Linux without PowerShell).
# Creates a virtual environment and installs dependencies. Run from the repo root in PowerShell.
$ErrorActionPreference = "Stop"
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r requirements.txt
$root = (Get-Location).Path
Write-Host "Done. In each new PowerShell window run:"
Write-Host "  `$env:PYTHONPATH = '$root\packages\protocol;$root\services\control_plane;$root\services\windows_agent'"
Write-Host "Then: .\.venv\Scripts\python -m kali_control_plane   (see docs/QUICKSTART.md)"
