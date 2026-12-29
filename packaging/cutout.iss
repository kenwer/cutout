; Inno Setup script for the Windows installer. tools/installers.py passes the values that are checked
; below. An update runs the installer with /VERYSILENT /SUPPRESSMSGBOXES /RELAUNCH while the app ends.

#ifndef AppVersion
  #error Pass /DAppVersion=<a.b.c>
#endif
#ifndef SourceDir
  #error Pass /DSourceDir=<folder with the app>
#endif
#ifndef IconFile
  #error Pass /DIconFile=<file with the icon>
#endif

; Never change these two. Windows recognizes the installed app by the ID. The name of the mutex is also
; in src/cutout/core/running_mutex.py, and an installer has to find the app of any older version.
#define Id "{BF873AD8-C31F-4959-BD2B-88304A8B5584}"
#define RunningMutex "de.ken.cutout.running"

[Setup]
AppId={{#Id}
AppName=Cutout
AppVersion={#AppVersion}
AppPublisher=de.ken
AppPublisherURL=https://github.com/kenwer/cutout
VersionInfoVersion={#AppVersion}.0
; For the current user only, so that neither installing nor updating needs an admin. The folder is
; %LOCALAPPDATA%\Programs\Cutout.
PrivilegesRequired=lowest
DefaultDirName={autopf}\Cutout
; Always the same folder, because an update empties it, see CheckFolder.
DisableDirPage=yes
UsePreviousAppDir=no
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\Cutout.exe
SetupIconFile={#IconFile}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern

[InstallDelete]
; Leaves exactly the files of the new version. CheckFolder has made sure that all of them are ours.
Type: filesandordirs; Name: "{app}\*"

[UninstallDelete]
; Only what the app has made, and never the whole folder, which can contain other files. First the
; cutout model, see model_file.py and model_installer.py.
Type: files; Name: "{localappdata}\Cutout\BiRefNet-V2-DIS5K.onnx"
Type: files; Name: "{localappdata}\Cutout\.BiRefNet-V2-DIS5K.onnx.part"
Type: files; Name: "{localappdata}\Cutout\.BiRefNet-V2-DIS5K.onnx.lock"
; See settings.py
Type: files; Name: "{localappdata}\Cutout\settings.json"
Type: files; Name: "{localappdata}\Cutout\.settings.json.part"
; What Qt keeps to open the window faster
Type: files; Name: "{localappdata}\Cutout\cache\qmlcache\*.qmlc"
Type: dirifempty; Name: "{localappdata}\Cutout\cache\qmlcache"
Type: filesandordirs; Name: "{localappdata}\Cutout\cache\qtpipelinecache-*"
Type: dirifempty; Name: "{localappdata}\Cutout\cache"
Type: dirifempty; Name: "{localappdata}\Cutout"

[Dirs]
; Also removed if it was there before the installation, as with every update, but only if it is empty
Name: "{app}"; Flags: uninsalwaysuninstall

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Cutout"; Filename: "{app}\Cutout.exe"

[Run]
Filename: "{app}\Cutout.exe"; Description: "Start Cutout"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Cutout.exe"; Flags: nowait; Check: ShouldRelaunch

[Code]
function IsRunning: Boolean;
begin
  Result := CheckForMutexes('{#RunningMutex}');
end;

function ShouldRelaunch: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/RELAUNCH') = 0 then
      Result := WizardSilent;
end;

function InitializeSetup: Boolean;
var
  Tries: Integer;
begin
  if WizardSilent then
  begin
    { An update starts while the app still ends. That can take 30 seconds, if it was exporting. }
    Tries := 0;
    while IsRunning and (Tries < 120) do
    begin
      Sleep(500);
      Tries := Tries + 1;
    end;
  end
  else
    while IsRunning do
      if MsgBox('Cutout is running. Close it, then select Retry.', mbError, MB_RETRYCANCEL) = IDCANCEL then
        Break;
  Result := not IsRunning;
  if not Result then
    Log('Cutout is still running');
end;

function IsEmpty(Folder: String): Boolean;
var
  Found: TFindRec;
begin
  Result := True;
  if FindFirst(Folder + '\*', Found) then
  try
    repeat
      if (Found.Name <> '.') and (Found.Name <> '..') then
        Result := False;
    until not Result or not FindNext(Found);
  finally
    FindClose(Found);
  end;
end;

{ Return why the folder must not be emptied, or nothing if it is new, empty or has our app in it. }
function CheckFolder(Folder: String): String;
var
  Installed: String;
begin
  Result := '';
  { The option /DIR can still choose another folder. }
  if CompareText(Folder, ExpandConstant('{autopf}\Cutout')) <> 0 then
    Result := 'Cutout cannot be installed in another folder than ' + ExpandConstant('{autopf}\Cutout') + '.'
  else if DirExists(Folder) and not IsEmpty(Folder) then
  begin
    { Setup itself stores this for the app with our ID. }
    if not RegQueryStringValue(HKA, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#Id}_is1',
        'Inno Setup: App Path', Installed) or (CompareText(Installed, Folder) <> 0) then
      Result := 'The folder ' + Folder + ' already exists and may contain files of yours. ' +
        'Move or delete it, then install Cutout again.';
  end;
end;

{ Runs before anything is changed. A text stops the installation and is shown. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := CheckFolder(ExpandConstant('{app}'));
  { It can have been started while the first page was open. }
  if (Result = '') and IsRunning then
    Result := 'Cutout is running. Close it, then install it again.';
  if Result <> '' then
    Log(Result);
end;

function InitializeUninstall: Boolean;
begin
  Result := not IsRunning;
  if not Result then
    SuppressibleMsgBox('Cutout is running. Close it, then uninstall it again.', mbError, MB_OK, IDOK);
end;
