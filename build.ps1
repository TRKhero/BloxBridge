# Builds dist\BloxBridge.exe and dist\BloxBridge-Setup.exe. Needs Python from python.org.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$v = "7.8.1"
Invoke-WebRequest "https://github.com/rojo-rbx/rojo/releases/download/v$v/rojo-$v-windows-x86_64.zip" -OutFile rojo.zip -UseBasicParsing
Expand-Archive rojo.zip . -Force
Invoke-WebRequest "https://raw.githubusercontent.com/rojo-rbx/rojo/v$v/LICENSE.txt" -OutFile ROJO-LICENSE.txt -UseBasicParsing
Invoke-WebRequest "https://github.com/luau-lang/luau/releases/latest/download/luau-windows.zip" -OutFile luau.zip -UseBasicParsing
Expand-Archive luau.zip . -Force
Invoke-WebRequest "https://raw.githubusercontent.com/luau-lang/luau/master/LICENSE.txt" -OutFile LUAU-LICENSE.txt -UseBasicParsing
Invoke-WebRequest "https://go.microsoft.com/fwlink/p/?LinkId=2124703" -OutFile webview2setup.exe -UseBasicParsing
py -m pip install pyinstaller pywebview
if ($LASTEXITCODE -ne 0) { throw "Build failed: could not install PyInstaller. See the errors above." }
py -m PyInstaller --onefile --windowed --name BloxBridge --icon icon.ico --add-binary "rojo.exe;." --add-data "ROJO-LICENSE.txt;." --add-data "BloxBridgeErrors.lua;." --add-data "ui.html;." --add-data "mascot.css;." --add-data "blender_runner.py;." --add-binary "luau-compile.exe;." app.py
if ($LASTEXITCODE -ne 0) { throw "Build failed. Close BloxBridge if it is open, then try again." }
Copy-Item ROJO-LICENSE.txt dist

function Find-Iscc {
    Get-Item "${env:ProgramFiles(x86)}\Inno Setup *\ISCC.exe", "$env:ProgramFiles\Inno Setup *\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup *\ISCC.exe" -ErrorAction SilentlyContinue | Select-Object -Last 1
}
$iscc = Find-Iscc
if (-not $iscc -and (Get-Command winget -ErrorAction SilentlyContinue)) {
    winget install --id JRSoftware.InnoSetup -e --accept-source-agreements --accept-package-agreements
    $iscc = Find-Iscc
}
if (-not $iscc) { throw "dist\BloxBridge.exe is built, but the installer needs Inno Setup (jrsoftware.org). Install it and run this again." }
& $iscc.FullName installer.iss
if ($LASTEXITCODE -ne 0) { throw "The installer could not be made. See the errors above." }
Write-Host "Done: dist\BloxBridge-Setup.exe (give this file to new users)"
