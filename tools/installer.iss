; 싹싹김치 캡처 Inno Setup 인스톨러
; tools/package.py 가 자동으로 컴파일.
; 수동 빌드: "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" tools\installer.iss

; 화면에 보이는 이름
#define MyAppName "싹싹김치 캡쳐 도구"
; 설치 폴더, 실행 파일, 자동 실행 등록에 쓰는 예전 이름. 바꾸면 업데이트가 끊기거나 두 벌이 된다.
#define MyFileName "싹싹김치 캡처"
#define MyAppVersion "1.0.7"
#define MyAppPublisher "싹싹김치"
#define MyAppURL "https://github.com/gyqls051-arch/ssakssak-capture"
#define MyAppExeName "싹싹김치 캡처.exe"
#define SourceDir "..\dist\싹싹김치 캡처"

[Setup]
AppId={{B7A4F5E2-9C2D-4B1A-8E3F-1F2A3B4C5D6E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
; 이미 설치된 앱이 업데이트를 받을 때 비교하는 값이라 바꾸지 않는다.
VersionInfoProductName=SsakSsak Capture
VersionInfoDescription={#MyAppName} 설치
VersionInfoCompany={#MyAppPublisher}
VersionInfoProductVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={userpf}\{#MyFileName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=Setup_SsakKimchiCapture_{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\assets\brand\app.ico
WizardImageFile=installer-art\inno-side-*.bmp
WizardSmallImageFile=installer-art\inno-small-*.bmp
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
; LGPL 의무 충족 + 사용자 라이선스 인지 위해 동의 화면 표시
LicenseFile=..\LICENSE

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 바로가기 만들기"; GroupDescription: "추가 작업:"; Flags: unchecked
Name: "autostart"; Description: "Windows 시작 시 자동 실행"; GroupDescription: "추가 작업:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 라이선스/문서 — LGPL 의무 충족 (번들된 ffmpeg, PySide6 등의 라이선스 텍스트 보존)
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_LICENSES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; 예전 이름으로 만든 바로가기. 아래에서 새 이름으로 다시 만든다.
Type: files; Name: "{group}\{#MyFileName}.lnk"
Type: files; Name: "{userdesktop}\{#MyFileName}.lnk"; Tasks: desktopicon

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "SsakKimchi.Capture"
Name: "{group}\제거"; Filename: "{uninstallexe}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "SsakKimchi.Capture"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyFileName}"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "지금 실행"; Flags: nowait postinstall skipifsilent
