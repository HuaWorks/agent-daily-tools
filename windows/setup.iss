[Setup]
AppId={{38DEA17C-3672-4CC1-82AC-17D3D2561FF3}
AppName=Agent Daily Tools
AppVersion={#Version}
VersionInfoVersion={#Version}.0
AppPublisher=HuaWorks
AppPublisherURL=https://github.com/HuaWorks/agent-daily-tools
DefaultDirName={localappdata}\Programs\Agent Daily Tools
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#Output}
OutputBaseFilename=Agent-Daily-Tools-{#Version}-Windows-x64-Setup
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\Agent Daily Tools.exe
CloseApplications=yes
RestartApplications=no
WizardStyle=modern

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Agent Daily Tools"; Filename: "{app}\Agent Daily Tools.exe"

[Run]
Filename: "{app}\Agent Daily Tools.exe"; Description: "Launch Agent Daily Tools"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Agent Daily Tools.exe"; Flags: nowait; Check: RestartAfterUpdate

[Code]
function RestartAfterUpdate: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;
