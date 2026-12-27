; Rem Foundry trial installer (M0 packaging trial, spec 4.4 and 4.6). Inno Setup 7.1.1.
; Build (after installer/build-image.sh):
;   ISCC.exe /DVersion=<version> /DImage=<path to .wsl> /DWslMsi=<path to WSL .msi>
;     [/DModel=<path to model .gguf> /DMmproj=<path to its image reader .gguf>] installer\windows\remfoundry.iss
; Unsigned until signing is decided (decision 0006).

#ifndef Version
  #error Pass /DVersion=...
#endif
#ifndef Image
  #error Pass /DImage=path\to\remfoundry.wsl
#endif
#ifndef WslMsi
  #error Pass /DWslMsi=path\to\wsl.x64.msi
#endif

[Setup]
AppId={{7B0F6C1E-4E8B-4B7C-9C1A-5D2E3F4A6B70}
AppName=Rem Foundry
AppVersion={#Version}
AppPublisher=Rem Foundry
DefaultDirName={autopf}\Rem Foundry
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Windows 11 is checked in plain words by check-pc.ps1; this only stops very old systems.
MinVersion=10.0
; Required once the compressed payload passes 4.2 GB (the model can push it over).
DiskSpanning=yes
OutputDir=..\..\dist
OutputBaseFilename=RemFoundrySetup-{#Version}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Rem Foundry
CloseApplications=no

[Files]
; Helper scripts, extracted to a temporary folder before installing.
Source: "scripts\check-pc.ps1"; Flags: dontcopy
Source: "scripts\check-installed.ps1"; Flags: dontcopy
Source: "scripts\prepare-wsl.ps1"; Flags: dontcopy
Source: "{#WslMsi}"; DestName: "wsl.msi"; Flags: dontcopy
Source: "scripts\install-distro.ps1"; DestDir: "{app}"
Source: "scripts\uninstall.ps1"; DestDir: "{app}"
Source: "{#Image}"; DestDir: "{app}"; DestName: "remfoundry.wsl"; Flags: nocompression
#ifdef Model
Source: "{#Model}"; DestDir: "{app}"; DestName: "model.gguf"; Flags: nocompression
#endif
#ifdef Mmproj
Source: "{#Mmproj}"; DestDir: "{app}"; DestName: "mmproj.gguf"; Flags: nocompression
#endif

[INI]
Filename: "{autodesktop}\Rem Foundry.url"; Section: "InternetShortcut"; Key: "URL"; String: "http://localhost:3000/"

[UninstallDelete]
Type: files; Name: "{autodesktop}\Rem Foundry.url"

[Run]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; WorkingDir: "{app}"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\install-distro.ps1"" -Image ""{app}\remfoundry.wsl"" -Model ""{app}\model.gguf"" -Mmproj ""{app}\mmproj.gguf"" -DataDir ""{commonappdata}\RemFoundry\wsl"" -Out ""{app}\install-result.txt"""; \
  StatusMsg: "Preparing Rem Foundry and your AI. This can take several minutes..."; Flags: runhidden; \
  AfterInstall: CheckInstallResult
Filename: "http://localhost:3000/"; Description: "Open Rem Foundry"; Flags: postinstall shellexec nowait skipifsilent

[Code]
const
  RunOnceKey = 'Software\Microsoft\Windows\CurrentVersion\RunOnce';

function RunScript(const Script, Args: String; var Message: String): Integer;
var
  Code: Integer;
  OutFile: String;
  Text: AnsiString;
begin
  OutFile := ExpandConstant('{tmp}\result.txt');
  DeleteFile(OutFile);
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      '-NoProfile -ExecutionPolicy Bypass -File "' + Script + '" ' + Args + ' -Out "' + OutFile + '"',
      ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, Code) then
    Code := 1;
  Message := '';
  if LoadStringFromFile(OutFile, Text) then
    Message := String(Text);
  Result := Code;
end;

{ Spec 4.4 step 2: say in plain words whether the PC is suitable. }
function InitializeSetup(): Boolean;
var
  Message: String;
  Code: Integer;
begin
  RegDeleteValue(HKLM, RunOnceKey, 'RemFoundrySetup');
  { Another version installed: stop in plain words, never keep it and report success (M2 step 10). }
  ExtractTemporaryFile('check-installed.ps1');
  if RunScript(ExpandConstant('{tmp}\check-installed.ps1'), '-Version "{#Version}"', Message) = 2 then
  begin
    MsgBox(Message, mbError, MB_OK);
    Result := False;
    Exit;
  end;
  ExtractTemporaryFile('check-pc.ps1');
  Code := RunScript(ExpandConstant('{tmp}\check-pc.ps1'), '', Message);
  if Code = 2 then
  begin
    MsgBox(Message, mbError, MB_OK);
    Result := False;
  end
  else
  begin
    if Code = 1 then
      Result := MsgBox(Message + #13#10#13#10 + 'Continue with the installation?', mbInformation, MB_YESNO) = IDYES
    else
      Result := True;
  end;
end;

{ Copies this setup (and its .bin parts) to a local folder, so it can continue after a restart
  even if it was started from a USB drive. }
function CopySetupForResume(): String;
var
  Dir, Base: String;
  Rec: TFindRec;
begin
  Dir := ExpandConstant('{commonappdata}\RemFoundry\setup');
  ForceDirectories(Dir);
  Base := ExtractFileName(ExpandConstant('{srcexe}'));
  FileCopy(ExpandConstant('{srcexe}'), Dir + '\' + Base, False);
  if FindFirst(ExpandConstant('{src}\') + ChangeFileExt(Base, '') + '-*.bin', Rec) then
  try
    repeat
      FileCopy(ExpandConstant('{src}\') + Rec.Name, Dir + '\' + Rec.Name, False);
    until not FindNext(Rec);
  finally
    FindClose(Rec);
  end;
  Result := Dir + '\' + Base;
end;

{ Switches on WSL before files are copied. If Windows must restart, setup registers itself to
  continue after the restart (Inno Setup has no built-in resume) and asks for the restart. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Message, Resume: String;
  Code: Integer;
begin
  Result := '';
  ExtractTemporaryFile('prepare-wsl.ps1');
  ExtractTemporaryFile('wsl.msi');
  Code := RunScript(ExpandConstant('{tmp}\prepare-wsl.ps1'),
    '-WslMsi "' + ExpandConstant('{tmp}\wsl.msi') + '"', Message);
  if Code = 3 then
  begin
    Resume := CopySetupForResume();
    RegWriteStringValue(HKLM, RunOnceKey, 'RemFoundrySetup', '"' + Resume + '"');
    NeedsRestart := True;
    Result := 'Windows needs to restart once. Setup continues by itself after the restart.';
  end
  else if Code <> 0 then
    Result := Message + #13#10#13#10 + 'You can start setup again at any time; it continues where it stopped.';
end;

procedure CheckInstallResult();
var
  Text: AnsiString;
begin
  if LoadStringFromFile(ExpandConstant('{app}\install-result.txt'), Text) then
  begin
    if Pos('is ready', String(Text)) = 0 then
      MsgBox(String(Text), mbError, MB_OK);
  end
  else
    MsgBox('Setting up Rem Foundry did not finish. Start setup again to repair.', mbError, MB_OK);
end;

{ Spec 4.8: removal asks separately whether the shop's data should be deleted. Default: keep. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Args: String;
  Code: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    Args := '';
    if MsgBox('Also delete all of the shop''s data (quotes, drawings, history)?' + #13#10#13#10 +
        'Choose No to keep it. It is used again if Rem Foundry is installed later.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      Args := ' -DeleteData';
    Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile -ExecutionPolicy Bypass -File "' +
      ExpandConstant('{app}\uninstall.ps1') + '"' + Args, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
  end;
end;
