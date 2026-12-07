; SAIA installer (Inno Setup 6 or later).
; Build: iscc /DAppVersion=0.2.2 installer\saia.iss   (expects dist\SAIA.exe)
; Another app built on SAIA passes its own name, id and icon, for example:
;   iscc /DAppVersion=0.2.2 /DAppName=KIRA "/DAppGuid={{...}" /DIconFile=..\profile\kira.ico installer\saia.iss
; Installs for the current user only, so no administrator rights are needed.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppName
  #define AppName "SAIA"
#endif
#ifndef AppGuid
  #define AppGuid "{{7D4B2C1E-5A3F-4E8B-9C6D-2F1A0B3E4D5C}"
#endif
#ifndef AppPublisher
  #define AppPublisher "cgsong82"
#endif
#ifndef AppURL
  #define AppURL "https://github.com/cgsong82/saia"
#endif
#ifndef IconFile
  #define IconFile "..\web\saia.ico"
#endif
#define ExeName AppName + ".exe"

[Setup]
AppId={#AppGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
UsePreviousAppDir=yes
OutputDir=..\dist
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
; The app holds this mutex while it runs, so setup and uninstall ask the user to close it first.
AppMutex={#AppName}-App-Running
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription={#AppName} Setup
VersionInfoCopyright=Copyright 2026 cgsong82. Apache License 2.0.

[Languages]
#if FileExists(CompilerPath + "Languages\Korean.isl")
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
#endif
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.NodeNote=Claude and Codex run on Node.js. If Node.js is not installed yet, get it from nodejs.org, then open "Models" in {#AppName} and press "Install".
english.DeleteData=Also delete {#AppName} settings and sign-in data?%n%nThis removes the project list, model sign-ins and personal settings kept in the {#AppName} folder. Files in your project folders are not deleted.
#if FileExists(CompilerPath + "Languages\Korean.isl")
korean.NodeNote=Claude와 Codex는 Node.js에서 실행됩니다. Node.js가 아직 없으면 nodejs.org에서 설치한 뒤, {#AppName}의 "모델 상태"에서 "설치"를 누르세요.
korean.DeleteData={#AppName}의 설정과 로그인 정보도 지울까요?%n%n{#AppName} 폴더에 있는 과제 목록, 모델 로그인, 개인 설정이 지워집니다. 과제 폴더 안의 파일은 지우지 않습니다.
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\{#ExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; The update button runs setup with /SILENT /SAIARESTART=1 and expects the app to open again afterwards.
Filename: "{app}\{#ExeName}"; Flags: nowait; Check: RestartAfterUpdate

[Code]
function SetEnvironmentVariable(lpName, lpValue: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

function InitializeSetup(): Boolean;
begin
  // An older app may start setup with its own PyInstaller variables. The app started at the end
  // must unpack itself afresh instead of looking for the old app's temporary folder.
  SetEnvironmentVariable('PYINSTALLER_RESET_ENVIRONMENT', '1');
  Result := True;
end;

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
