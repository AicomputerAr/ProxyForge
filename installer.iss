; Inno Setup script - https://jrsoftware.org/isinfo.php
[Setup]
AppName=ProxyForge
AppVersion=1.3.3
AppPublisher=ProxyForge
DefaultDirName={autopf}\ProxyForge
DefaultGroupName=ProxyForge
OutputDir=dist
OutputBaseFilename=ProxyForge-Setup
SetupIconFile=assets\logo.ico
UninstallDisplayIcon={app}\ProxyForge.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\ProxyForge\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\ProxyForge"; Filename: "{app}\ProxyForge.exe"
Name: "{autodesktop}\ProxyForge"; Filename: "{app}\ProxyForge.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ProxyForge.exe"; Description: "Launch ProxyForge"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/F /IM sing-box.exe"; Flags: runhidden; RunOnceId: "killcore"
