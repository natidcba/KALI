# UNTESTED - never executed by the author (no Windows in the build environment); CI job `windows-agent-exe` runs it.
# Builds dist\kali-agent-portable\kali-agent.exe (+ zip). Requires: pip install -r requirements.txt pyinstaller
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$paths = "packages\protocol;services\control_plane;services\windows_agent"
pyinstaller --noconfirm --clean --onefile --name kali-agent --paths $paths `
  --hidden-import psutil --hidden-import pypdf --hidden-import docx --hidden-import openpyxl --hidden-import pptx --hidden-import PIL `
  services\windows_agent\kali_agent_entry.py
$out = "dist\kali-agent-portable"
New-Item -ItemType Directory -Force $out | Out-Null
Copy-Item dist\kali-agent.exe "$out\kali-agent.exe" -Force
@"
KALI agent (portable)
Run:  set KALI_KEY_PASSPHRASE=<choose a passphrase>   then   kali-agent.exe --portable enroll --server <URL> --token-file <file>
All data stays in the KALI-Data folder next to the exe; copy the folder + exe to move it. The key is passphrase-encrypted.
"@ | Set-Content "$out\README.txt"
Compress-Archive -Path "$out\*" -DestinationPath "dist\kali-agent-portable.zip" -Force
Write-Host "Built dist\kali-agent-portable.zip"
