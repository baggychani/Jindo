#define MyAppName "진도 - 한국어교육 단어 레벨 검사기"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppPublisher "Bae Gichan"
#define MyAppExeName "KVocabGuard.exe"
#define MyBuildDir "dist\KVocabGuard"
#ifndef MyOutputDir
  #define MyOutputDir GetEnv("USERPROFILE") + "\Desktop"
#endif

; 업데이트할 때마다 관리자 승인을 묻지 않도록 사용자 폴더에 설치한다.
; admin은 예전 방식으로 설치한 PC를 재현하는 설치 시험에서만 쓴다.
#ifndef MyPrivileges
  #define MyPrivileges "lowest"
#endif
#ifndef MyOutputName
  #define MyOutputName "Jindo-Setup"
#endif

[Setup]
AppId={{8F3C2A1B-4D5E-6F70-8A9B-0C1D2E3F4A5B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
VersionInfoVersion={#MyAppVersion}
PrivilegesRequired={#MyPrivileges}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\진도
UninstallDisplayIcon={app}\{#MyAppExeName}
InfoAfterFile=release\complete.txt
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#MyOutputDir}
OutputBaseFilename={#MyOutputName}
SetupIconFile=src\kvocab_desktop\assets\setup_icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes
CloseApplicationsFilter=KVocabGuard.exe,kvocab-sidecar.exe
RestartApplications=no

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#MyBuildDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#MyBuildDir}\KVocabUpdate.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#MyBuildDir}\engine\*"; DestDir: "{app}\engine"; Flags: ignoreversion recursesubdirs createallsubdirs

[INI]
Filename: "{app}\installed.marker"; Section: "KVocabGuard"; Key: "Version"; String: "{#MyAppVersion}"

[UninstallDelete]
Type: files; Name: "{app}\installed.marker"

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  OldKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F3C2A1B-4D5E-6F70-8A9B-0C1D2E3F4A5B}_is1';

// 설치 프로그램의 창도 앱과 제목이 같을 수 있어 창 제목 대신 실행 파일로 찾는다.
function AppIsRunning: Boolean;
var
  Locator, Service, Items: Variant;
begin
  Result := False;
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('', 'root\CIMV2');
    Items := Service.ExecQuery('SELECT ProcessId FROM Win32_Process WHERE Name = "{#MyAppExeName}"');
    Result := Items.Count > 0;
  except
    Log('실행 중인 앱을 확인하지 못했습니다. ' + GetExceptionMessage);
  end;
end;

// 예전 설치판은 모든 사용자용 폴더에 설치됐다. 두 벌이 남지 않도록 먼저 제거한다.
// 어휘와 허용어는 사용자 폴더에 따로 있어서 지워지지 않는다.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Uninstaller: String;
  Code, I: Integer;
begin
  Result := '';
  if IsAdminInstallMode or
     not RegQueryStringValue(HKLM64, OldKey, 'UninstallString', Uninstaller) then
    Exit;
  Uninstaller := RemoveQuotes(Uninstaller);
  if not FileExists(Uninstaller) then
    Exit;
  if AppIsRunning then
  begin
    Result := '열려 있는 진도 창을 닫고 다시 시도해 주세요.';
    Exit;
  end;
  if ShellExec('runas', Uninstaller, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '',
    SW_HIDE, ewWaitUntilTerminated, Code) then
  begin
    Log(Format('예전 제거 프로그램의 종료 코드 %d', [Code]));
    // 제거 프로그램은 임시 복사본으로 옮겨 실행되므로 등록 정보가 사라질 때까지 기다린다.
    for I := 1 to 240 do
    begin
      if not RegKeyExists(HKLM64, OldKey) then
        Exit;
      Sleep(250);
    end;
  end else
    Log('예전 제거 프로그램을 실행하지 못했습니다. ' + SysErrorMessage(Code));
  Result := '예전에 설치한 진도를 제거하지 못했습니다. Windows 설정의 앱 목록에서 제거한 뒤 다시 설치해 주세요.';
end;
