; Inno Setup 6 script for Arc Raiders Conditions (Windows installer).
; Build after PyInstaller (see README.md in this folder):
;   iscc packaging\windows\installer.iss /DAppVersion=1.2.3
; Output: packaging\windows\output\ArcRaidersConditions-Setup-<version>.exe

#ifndef AppVersion
  #define AppVersion "1.0.1"
#endif

#define AppName "Arc Raiders Conditions"
#define AppPublisher "arcRaidersAPI"
#define AppExeName "ArcRaidersConditions.exe"
#define ProjectRoot "..\.."
#define DistDir ProjectRoot + "\dist\ArcRaidersConditions"

[Setup]
AppId={{8E2B7A54-3C1F-4D0B-9E6A-7B5C2D1F4A63}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\ArcRaidersConditions
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=output
OutputBaseFilename=ArcRaidersConditions-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#AppExeName}
CloseApplications=yes
UsePreviousAppDir=yes
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
VersionInfoVersion={#AppVersion}.0
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"; AppUserModelID: "arcraiders.conditions"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"; AppUserModelID: "arcraiders.conditions"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
