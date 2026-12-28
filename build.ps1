# Builds dist\BloxBridge.exe. Needs Python from python.org.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$v = "7.8.0"
Invoke-WebRequest "https://github.com/rojo-rbx/rojo/releases/download/v$v/rojo-$v-windows-x86_64.zip" -OutFile rojo.zip -UseBasicParsing
Expand-Archive rojo.zip . -Force
Invoke-WebRequest "https://raw.githubusercontent.com/rojo-rbx/rojo/v$v/LICENSE.txt" -OutFile ROJO-LICENSE.txt -UseBasicParsing
Invoke-WebRequest "https://github.com/luau-lang/luau/releases/latest/download/luau-windows.zip" -OutFile luau.zip -UseBasicParsing
Expand-Archive luau.zip . -Force
py -m pip install pyinstaller pywebview
if ($LASTEXITCODE -ne 0) { throw "Build failed: could not install PyInstaller. See the errors above." }
py -m PyInstaller --onefile --windowed --name BloxBridge --add-binary "rojo.exe;." --add-data "ROJO-LICENSE.txt;." --add-data "BloxBridgeErrors.lua;." --add-data "ui.html;." --add-data "mascot.css;." --add-data "blender_runner.py;." --add-binary "luau-compile.exe;." app.py
if ($LASTEXITCODE -ne 0) { throw "Build failed. Close BloxBridge if it is open, then try again." }
Copy-Item ROJO-LICENSE.txt dist
Write-Host "Done: dist\BloxBridge.exe"
