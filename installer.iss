; Clipwich installer. Run build-installer.bat to turn this into dist\Clipwich-Setup.exe
#define AppName "Clipwich"
#define AppVersion "8.3"
#define AppBy "Marcus"

[Setup]
AppId={{9B60D1B4-508F-4204-A52B-7A1655CB77B1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppBy}
DefaultDirName={localappdata}\Programs\{#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename=Clipwich-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
#ifexist "LICENSE.txt"
LicenseFile=LICENSE.txt
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "app.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "core.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "engine.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "downloads.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "groq.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "recheck.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "track.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "post.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "twitch.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "stats.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "voices.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "music.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "music\*"; DestDir: "{app}\music"; Flags: ignoreversion
Source: "FONT-LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "api.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "ui.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "about.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "install-tools.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "app.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "debug.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "api.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "example.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "API.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion
#ifexist "LICENSE.txt"
Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
#endif

[InstallDelete]
; shortcuts from when the app was called My Clipper
Type: files; Name: "{autoprograms}\My Clipper.lnk"
Type: files; Name: "{autoprograms}\My Clipper API.lnk"
Type: files; Name: "{autodesktop}\My Clipper.lnk"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon
Name: "{autoprograms}\{#AppName} API"; Filename: "{app}\api.bat"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{autoprograms}\Uninstall {#AppName}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\install-tools.bat"; WorkingDir: "{app}"; StatusMsg: "Installing Python, FFmpeg and the AI tools. This can take a while..."; Flags: waituntilterminated
Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}"; Description: "Open {#AppName}"; Flags: postinstall nowait skipifsilent; Check: AppIsReady

[UninstallDelete]
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\__pycache__"

[Code]
function AppIsReady: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\.venv\Scripts\pythonw.exe'));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
    if MsgBox('Also delete Clipwich''s settings and downloaded speech models? This frees disk space.' + #13#10#13#10 + 'Your videos and clips are NOT deleted.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{localappdata}\MyClipper'), True, True, True);
end;

function InitializeSetup: Boolean;
var
  Code: Integer;
begin
  Result := True;
  if (not Exec(ExpandConstant('{cmd}'), '/c where winget', '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
    Result := MsgBox('Windows Package Manager (winget) was not found. Setup needs it to install Python, FFmpeg and the other tools. Install "App Installer" from the Microsoft Store first.' + #13#10#13#10 + 'Continue anyway?', mbConfirmation, MB_YESNO) = IDYES;
end;
