#define MyAppName "진도 - 한국어교육 단어 레벨 검사기"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Bae Gichan"
#define MyAppExeName "KVocabGuard.exe"
#define MyBuildDir "dist\KVocabGuard"
#ifndef MyOutputDir
  #define MyOutputDir GetEnv("USERPROFILE") + "\Desktop"
#endif

[Setup]
AppId={{8F3C2A1B-4D5E-6F70-8A9B-0C1D2E3F4A5B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\진도
UninstallDisplayIcon={app}\{#MyAppExeName}
InfoAfterFile=release\complete.txt
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#MyOutputDir}
OutputBaseFilename=KVocabGuard_v{#MyAppVersion}_Setup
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
