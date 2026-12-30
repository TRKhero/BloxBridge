; Makes dist\BloxBridge-Setup.exe. Run by build.ps1.
[Setup]
AppId={{6F1B7C52-3A8E-4D0B-9C6E-BB1D0E5A7F44}
AppName=BloxBridge
AppVersion=47
DefaultDirName={localappdata}\Programs\BloxBridge
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=BloxBridge-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\BloxBridge.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
InfoAfterFile=after-install.txt
CloseApplications=yes

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"

[Files]
Source: "dist\BloxBridge.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "ROJO-LICENSE.txt"; DestDir: "{app}"
Source: "LUAU-LICENSE.txt"; DestDir: "{app}"
Source: "webview2setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{autoprograms}\BloxBridge"; Filename: "{app}\BloxBridge.exe"
Name: "{autodesktop}\BloxBridge"; Filename: "{app}\BloxBridge.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\webview2setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft WebView2..."; Check: NeedsWebView2
Filename: "{app}\BloxBridge.exe"; Description: "Open BloxBridge"; Flags: postinstall nowait skipifsilent

[Code]
function HasVersion(Root: Integer; Key: String): Boolean;
var V: String;
begin
  Result := RegQueryStringValue(Root, Key + '\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', V) and (V <> '') and (V <> '0.0.0.0');
end;

function NeedsWebView2: Boolean;
begin
  Result := not (HasVersion(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients')
    or HasVersion(HKCU, 'Software\Microsoft\EdgeUpdate\Clients'));
end;
