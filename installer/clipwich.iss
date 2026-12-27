; Clipwich installer. "Make installer.bat", one folder up, turns this into Clipwich-Setup.exe
#define AppName "Clipwich"
#define AppVersion "9.0"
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
SourceDir=..
OutputDir=.
OutputBaseFilename=Clipwich-Setup
SetupIconFile=app\icon.ico
UninstallDisplayIcon={app}\app\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
LicenseFile=LICENSE.txt

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

; The installed folder:
;   app       the program
;   runtime   Python and its packages
;   extra     repair, error window, API, licences
[InstallDelete]
; everything before 9.0 lay loose in the main folder
Type: files; Name: "{app}\app.py"
Type: files; Name: "{app}\core.py"
Type: files; Name: "{app}\engine.py"
Type: files; Name: "{app}\downloads.py"
Type: files; Name: "{app}\groq.py"
Type: files; Name: "{app}\recheck.py"
Type: files; Name: "{app}\track.py"
Type: files; Name: "{app}\post.py"
Type: files; Name: "{app}\twitch.py"
Type: files; Name: "{app}\stats.py"
Type: files; Name: "{app}\voices.py"
Type: files; Name: "{app}\music.py"
Type: files; Name: "{app}\api.py"
Type: files; Name: "{app}\ui.html"
Type: files; Name: "{app}\about.json"
Type: files; Name: "{app}\requirements.txt"
Type: files; Name: "{app}\install-tools.bat"
Type: files; Name: "{app}\setup.bat"
Type: files; Name: "{app}\app.bat"
Type: files; Name: "{app}\debug.bat"
Type: files; Name: "{app}\api.bat"
Type: files; Name: "{app}\example.py"
Type: files; Name: "{app}\API.md"
Type: files; Name: "{app}\README.txt"
Type: files; Name: "{app}\FONT-LICENSE.txt"
Type: files; Name: "{app}\LICENSE.txt"
Type: files; Name: "{app}\icon.ico"
Type: filesandordirs; Name: "{app}\music"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\app"
; shortcuts from when the app was called My Clipper, and the API shortcut that is now in extra
Type: files; Name: "{autoprograms}\My Clipper.lnk"
Type: files; Name: "{autoprograms}\My Clipper API.lnk"
Type: files; Name: "{autoprograms}\{#AppName} API.lnk"
Type: files; Name: "{autodesktop}\My Clipper.lnk"

[Files]
Source: "app\*"; DestDir: "{app}\app"; Excludes: "__pycache__"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "extra\*"; DestDir: "{app}\extra"; Flags: ignoreversion
Source: "LICENSE.txt"; DestDir: "{app}\extra"; Flags: ignoreversion
Source: "README.txt"; DestDir: "{app}\extra"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}\app"; IconFilename: "{app}\app\icon.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}\app"; IconFilename: "{app}\app\icon.ico"; Tasks: desktopicon
Name: "{autoprograms}\Uninstall {#AppName}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\extra\Repair.bat"; Parameters: "setup"; WorkingDir: "{app}\extra"; StatusMsg: "Installing Python, FFmpeg and the AI tools. This can take a while..."; Flags: waituntilterminated
Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}\app"; Description: "Open {#AppName}"; Flags: postinstall nowait skipifsilent; Check: AppIsReady

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app"

[Code]
function AppIsReady: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\runtime\Scripts\pythonw.exe'));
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
