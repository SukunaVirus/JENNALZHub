#ifndef AppVersion
  #define AppVersion "0.1.0-alpha.6"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\JENNALZHub"
#endif

[Setup]
AppId={{A59F5DF7-3B8A-4C41-BB9C-9C3F9C98A18E}
AppName=JENNALZHub
AppVersion={#AppVersion}
AppVerName=JENNALZHub {#AppVersion}
AppPublisher=JENNALZHub Project
DefaultDirName={localappdata}\Programs\JENNALZHub
DefaultGroupName=JENNALZHub
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=..\artifacts
OutputBaseFilename=JENNALZ-HUB-Setup-x64
SetupIconFile=..\assets\brand\JENNALZHub.ico
UninstallDisplayIcon={app}\JENNALZHub.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupLogging=yes
CloseApplications=yes
RestartApplications=no
VersionInfoVersion=0.1.0.6
VersionInfoCompany=JENNALZHub Project
VersionInfoDescription=Controller-first Windows desktop and media hub
VersionInfoProductName=JENNALZHub
VersionInfoProductVersion=0.1.0.6

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked
Name: "shellmode"; Description: "Use JENNALZHub instead of Windows Explorer at sign-in (advanced; reversible)"; GroupDescription: "Advanced options:"; Flags: checkedonce

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\JENNALZHub"; Filename: "{app}\JENNALZHub.exe"; IconFilename: "{app}\JENNALZHub.exe"
Name: "{autoprograms}\Restore Windows Explorer"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\Restore-ShellMode.ps1"" -OnlyIfJENNALZ"; WorkingDir: "{app}"
Name: "{autodesktop}\JENNALZHub"; Filename: "{app}\JENNALZHub.exe"; IconFilename: "{app}\JENNALZHub.exe"; Tasks: desktopicon

[Run]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\Install-ShellMode.ps1"""; Flags: runhidden waituntilterminated; Tasks: shellmode
Filename: "{app}\JENNALZHub.exe"; Description: "Launch JENNALZHub"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\Restore-ShellMode.ps1"" -OnlyIfJENNALZ"; Flags: runhidden waituntilterminated

[UninstallDelete]
Type: files; Name: "{userstartup}\JENNALZHub.vbs"
Type: files; Name: "{userstartup}\JENNALZHub.lnk"
Type: files; Name: "{userstartup}\JENNALZ HUB.vbs"
Type: files; Name: "{userstartup}\JENNALZ HUB.lnk"
