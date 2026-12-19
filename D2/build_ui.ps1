param([string]$Python = "python")
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
& $Python icon_build.py
if ($LASTEXITCODE) { throw "icon build failed" }
& $Python -m PyInstaller --noconfirm --log-level WARN --onefile --windowed --name RocoLab-D2.23 --icon lab.ico --add-data "ui:ui" --add-data "../output/ladder.sqlite:output" --distpath ../release --workpath ../.ui-build workbench.py
if ($LASTEXITCODE) { throw "PyInstaller failed" }
