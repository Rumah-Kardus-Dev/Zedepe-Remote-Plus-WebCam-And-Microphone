#ifndef EnvFile
  #define EnvFile ".env.example"
#endif

#if EnvFile == ".env"
  #define PinFlags "postinstall runascurrentuser unchecked"
#else
  #define PinFlags "postinstall runascurrentuser"
#endif

[Setup]
AppId=Zedepe Remote
AppName=Zedepe Remote Plus
AppVersion=1.4.4
AppPublisher=ZEDEPE
AppContact=Rumah Kardus Dev
AppComments=Developed by Rumah Kardus Dev
AppCopyright=Copyright (C) 2026 ZEDEPE
VersionInfoVersion=1.4.4
VersionInfoCompany=ZEDEPE
VersionInfoDescription=Zedepe Remote Setup - Rumah Kardus Dev
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\zr.exe
DefaultDirName=C:\Zedepe Remote
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=yes
OutputDir=output
OutputBaseFilename=zedepe_remote_plus_v1.4.4

[Tasks]
Name: path; Description: "Add to PATH"

[Files]
Source: "icons\*"; DestDir: "{app}\icons"; Flags: ignoreversion
Source: "vendor\vbcable\*"; DestDir: "{app}\vbcable"; Flags: recursesubdirs ignoreversion
Source: "dist\zr\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "index.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "storage.js"; DestDir: "{app}"; Flags: ignoreversion
Source: "music.js"; DestDir: "{app}"; Flags: ignoreversion
Source: "favicon.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#EnvFile}"; DestDir: "{app}\database"; DestName: ".env"; Flags: onlyifdoesntexist

[Registry]
Root: HKLM; Subkey: "SYSTEM\CurrentControlSet\Control\Session Manager\Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Tasks: path; Check: NeedsPath

[Run]
Filename: "{sys}\icacls.exe"; Parameters: """{app}"" /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F *S-1-5-32-545:(OI)(CI)RX"; Flags: runhidden
Filename: "{app}\vbcable\VBCABLE_Setup_x64.exe"; Parameters: "-i -h"; Description: "Install VB-CABLE virtual microphone (donationware by VB-Audio, www.vb-cable.com)"; Flags: postinstall runascurrentuser waituntilterminated; Check: NeedsCable
Filename: "{sys}\notepad.exe"; Parameters: """{app}\database\.env"""; Description: "Set up PIN"; Flags: {#PinFlags}

[UninstallRun]
Filename: "{app}\zr.exe"; Parameters: "stop"; Flags: runhidden; RunOnceId: "stop"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\database"
Type: filesandordirs; Name: "{app}\icons"
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\sounds"
Type: filesandordirs; Name: "{app}\cache"
Type: filesandordirs; Name: "{app}\certs"
Type: files; Name: "{app}\.secret"
Type: files; Name: "{app}\deck.json"
Type: files; Name: "{app}\music.json"
Type: files; Name: "{app}\zr.log"
Type: files; Name: "{app}\.env"
Type: dirifempty; Name: "{app}"

[Code]
const Key = 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment';

function NeedsPath: Boolean;
var P: string;
begin
  Result := not RegQueryStringValue(HKLM, Key, 'Path', P) or (Pos(Lowercase(';' + ExpandConstant('{app}') + ';'), Lowercase(';' + P + ';')) = 0);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var Dir: string; Item: TFindRec;
begin
  Result := True;
  if CurPageID <> wpSelectDir then exit;
  Dir := RemoveBackslashUnlessRoot(WizardDirValue);
  if FileExists(AddBackslash(Dir) + 'zr.exe') then exit;
  if Length(Dir) <= 3 then Result := False
  else if FindFirst(AddBackslash(Dir) + '*', Item) then
  begin
    try
      repeat
        if (Item.Name <> '.') and (Item.Name <> '..') then Result := False;
      until not FindNext(Item);
    finally
      FindClose(Item);
    end;
  end;
  if not Result then MsgBox('Choose a new or empty folder, for example D:\Zedepe Remote.', mbError, MB_OK);
end;

function NeedsCable: Boolean;
var C: Integer;
begin
  Result := not Exec('powershell.exe', '-NoProfile -Command "if (Get-CimInstance Win32_SoundDevice | Where-Object Name -like ''*VB-Audio Virtual Cable*'') { exit 1 }"', '', SW_HIDE, ewWaitUntilTerminated, C) or (C = 0);
end;

procedure MoveToData(N: String);
begin
  RenameFile(ExpandConstant('{app}\') + N, ExpandConstant('{app}\database\') + N);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var C: Integer;
begin
  Exec(ExpandConstant('{sys}\sc.exe'), 'stop ZedepeRemote', '', SW_HIDE, ewWaitUntilTerminated, C);
  Exec(ExpandConstant('{sys}\schtasks.exe'), '/end /tn Zedepe', '', SW_HIDE, ewWaitUntilTerminated, C);
  Exec(ExpandConstant('{sys}\schtasks.exe'), '/delete /tn Zedepe /f', '', SW_HIDE, ewWaitUntilTerminated, C);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM zr.exe', '', SW_HIDE, ewWaitUntilTerminated, C);
  ForceDirectories(ExpandConstant('{app}\database'));
  MoveToData('.env');
  MoveToData('.secret');
  MoveToData('deck.json');
  MoveToData('music.json');
  MoveToData('sounds');
  MoveToData('certs');
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var P: string;
begin
  if (Step = usPostUninstall) and RegQueryStringValue(HKLM, Key, 'Path', P) then
  begin
    StringChangeEx(P, ';' + ExpandConstant('{app}'), '', True);
    RegWriteExpandStringValue(HKLM, Key, 'Path', P);
  end;
end;
