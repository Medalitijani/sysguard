#define AppName "SysGuard"
#define AppVersion "2.0.0"
#define AppPublisher "SysGuard"
#define AppExe "SysGuard.exe"

[Setup]
AppId={{7B02F4F2-5A89-4C3E-9C4A-8D56B9A1D2E0}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\SysGuard
DefaultGroupName=SysGuard
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=SysGuard-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExe}
ArchitecturesInstallIn64BitMode=x64
ArchitecturesAllowed=x64

[Files]
Source: "..\dist\SysGuard.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\SysGuardAgent.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\agent\README.md"; DestDir: "{app}\docs"; DestName: "Agent-README.md"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\SysGuard"; Filename: "{app}\SysGuard.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\SysGuard"; Filename: "{app}\SysGuard.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\SysGuard.exe"; Description: "Launch SysGuard"; Flags: postinstall nowait skipifsilent
