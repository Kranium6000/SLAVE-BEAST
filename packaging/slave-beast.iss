#ifndef AppVersion
  #error AppVersion required
#endif
[Setup]
AppId={{39D77292-85F2-442D-B68D-18FBEDDAFEC5}
AppName=SLAVE BEAST
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\SLAVE BEAST
DefaultGroupName=SLAVE BEAST
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
OutputBaseFilename=SLAVE-BEAST-{#AppVersion}-Setup-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\build\slave-beast.ico
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\SLAVE BEAST.exe
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Files]
Source: "..\dist\SLAVE BEAST\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\SLAVE BEAST"; Filename: "{app}\SLAVE BEAST.exe"
Name: "{autodesktop}\SLAVE BEAST"; Filename: "{app}\SLAVE BEAST.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\SLAVE BEAST.exe"; Description: "Launch SLAVE BEAST"; Flags: nowait postinstall skipifsilent
