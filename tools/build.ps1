# Builds dist\ScribeX101.exe, a single file that does not need Python.
# Usage: powershell -ExecutionPolicy Bypass -File tools\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$tmp = Join-Path $env:TEMP "scribex101-build"
$py = Join-Path $tmp "venv\Scripts\python.exe"
if (-not (Test-Path $py)) { python -m venv (Join-Path $tmp "venv") }
& $py -m pip install -q "PySide6-Essentials==6.12.1" "pyinstaller==6.22.3"
if ($LASTEXITCODE) { throw "installation failed" }
Push-Location $root
try {
    $ico = Join-Path $tmp "icon.ico"
    & $py -c "import sys; sys.path.insert(0, '.'); from PySide6.QtGui import QGuiApplication; a = QGuiApplication([]); from scribex101 import theme; sys.exit(not theme.logo(256).save(sys.argv[1]))" $ico
    if ($LASTEXITCODE) { throw "icon failed" }
    & $py -m PyInstaller --noconfirm --clean --onefile --windowed --icon $ico --name ScribeX101 --log-level WARN `
        --exclude-module tkinter --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtQml `
        --add-data ((Join-Path $root 'scribex101\locales') + ';scribex101\locales') `
        --distpath dist --workpath (Join-Path $tmp "build") --specpath $tmp run.py
    if ($LASTEXITCODE) { throw "build failed" }
} finally { Pop-Location }
Get-Item (Join-Path $root "dist\ScribeX101.exe") | Select-Object Name, Length
