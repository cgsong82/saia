; SAIA installer (Inno Setup 6 or later).
; Build: iscc /DAppVersion=0.1.0 installer\saia.iss   (expects dist\SAIA.exe)
; Installs for the current user only, so no administrator rights are needed.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{7D4B2C1E-5A3F-4E8B-9C6D-2F1A0B3E4D5C}
AppName=SAIA
AppVersion={#AppVersion}
AppVerName=SAIA {#AppVersion}
AppPublisher=cgsong82
AppPublisherURL=https://github.com/cgsong82/saia
AppSupportURL=https://github.com/cgsong82/saia/issues
AppUpdatesURL=https://github.com/cgsong82/saia/releases
PrivilegesRequired=lowest
DefaultDirName={autopf}\SAIA
DisableProgramGroupPage=yes
DisableDirPage=auto
UsePreviousAppDir=yes
OutputDir=..\dist
OutputBaseFilename=SAIA-Setup-{#AppVersion}
SetupIconFile=..\web\saia.ico
UninstallDisplayIcon={app}\SAIA.exe
UninstallDisplayName=SAIA
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
; SAIA.exe holds this mutex while it runs, so setup and uninstall ask the user to close it first.
AppMutex=SAIA-App-Running
VersionInfoVersion={#AppVersion}
VersionInfoProductName=SAIA
VersionInfoProductVersion={#AppVersion}
VersionInfoCompany=cgsong82
VersionInfoDescription=SAIA Setup
VersionInfoCopyright=Copyright 2026 cgsong82. Apache License 2.0.

[Languages]
#if FileExists(CompilerPath + "Languages\Korean.isl")
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
#endif
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.NodeNote=Claude and Codex run on Node.js. If Node.js is not installed yet, get it from nodejs.org, then open "Models" in SAIA and press "Install".
english.DeleteData=Also delete SAIA settings and sign-in data?%n%nThis removes the project list, model sign-ins and personal settings kept in the SAIA folder. Files in your project folders are not deleted.
#if FileExists(CompilerPath + "Languages\Korean.isl")
korean.NodeNote=Claude와 Codex는 Node.js에서 실행됩니다. Node.js가 아직 없으면 nodejs.org에서 설치한 뒤, SAIA의 "모델 상태"에서 "설치"를 누르세요.
korean.DeleteData=SAIA의 설정과 로그인 정보도 지울까요?%n%nSAIA 폴더에 있는 과제 목록, 모델 로그인, 개인 설정이 지워집니다. 과제 폴더 안의 파일은 지우지 않습니다.
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\SAIA.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\SAIA"; Filename: "{app}\SAIA.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\SAIA"; Filename: "{app}\SAIA.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\SAIA.exe"; Description: "{cm:LaunchProgram,SAIA}"; Flags: nowait postinstall skipifsilent
; SAIA's update button runs setup with /SILENT /SAIARESTART=1 and expects SAIA to open again afterwards.
Filename: "{app}\SAIA.exe"; Flags: nowait; Check: RestartAfterUpdate

[Code]
function RestartAfterUpdate(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:SAIARESTART|0}') = '1');
end;

function NodeInstalled(): Boolean;
var
  Path: String;
begin
  Result := RegQueryStringValue(HKLM, 'SOFTWARE\Node.js', 'InstallPath', Path) or
            RegQueryStringValue(HKCU, 'SOFTWARE\Node.js', 'InstallPath', Path) or
            FileExists(ExpandConstant('{commonpf}\nodejs\node.exe'));
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and not NodeInstalled() then
    WizardForm.FinishedLabel.Caption := WizardForm.FinishedLabel.Caption + #13#10#13#10 + CustomMessage('NodeNote');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent() then
    if MsgBox(CustomMessage('DeleteData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{app}'), True, True, True);
end;
