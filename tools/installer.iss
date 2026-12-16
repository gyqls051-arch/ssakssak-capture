; 싹싹캡처 Inno Setup 인스톨러
; tools/package.py 가 자동으로 컴파일.
; 수동 빌드: "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" tools\installer.iss

; 화면에 보이는 이름
#define MyAppName "싹싹캡처"
; 1.0.8 설치본이 만든 바로가기 이름. 1.0.7 까지의 이름은 아래 MyFileName 과 같다.
#define MyOldAppName "싹싹김치 캡쳐 도구"
; 설치 폴더, 실행 파일, 자동 실행 등록에 쓰는 예전 이름. 바꾸면 업데이트가 끊기거나 두 벌이 된다.
#define MyFileName "싹싹김치 캡처"
#define MyAppVersion "1.0.9"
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
; 1.0.8 까지의 설치본이 깐 Qt 부품. 덮어 설치하면 남으므로 파일 하나씩 지운다(Virtual Keyboard 는 GPL 전용).
; 폴더째나 와일드카드로 지우지 않는다. tests/test_bundle_parts.py 가 이 목록을 본다.
Type: files; Name: "{app}\_internal\PySide6\Qt6VirtualKeyboard.dll"
Type: files; Name: "{app}\_internal\PySide6\plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll"
Type: files; Name: "{app}\_internal\PySide6\Qt6Qml.dll"
Type: files; Name: "{app}\_internal\PySide6\Qt6QmlMeta.dll"
Type: files; Name: "{app}\_internal\PySide6\Qt6QmlModels.dll"
Type: files; Name: "{app}\_internal\PySide6\Qt6QmlWorkerScript.dll"
Type: files; Name: "{app}\_internal\PySide6\Qt6Quick.dll"
Type: files; Name: "{app}\_internal\PySide6\Qt6Pdf.dll"
Type: files; Name: "{app}\_internal\PySide6\opengl32sw.dll"
Type: files; Name: "{app}\_internal\PySide6\plugins\imageformats\qpdf.dll"
; 예전 이름으로 만든 바로가기 가운데 손대지 않은 것만 지운다. 아래에서 새 이름으로 다시 만든다.
Type: files; Name: "{group}\{#MyFileName}.lnk"; Check: IsUntouchedShortcut('{group}\{#MyFileName}.lnk')
Type: files; Name: "{userdesktop}\{#MyFileName}.lnk"; Tasks: desktopicon; Check: IsUntouchedShortcut('{userdesktop}\{#MyFileName}.lnk')
Type: files; Name: "{group}\{#MyOldAppName}.lnk"; Check: IsUntouchedShortcut('{group}\{#MyOldAppName}.lnk')
Type: files; Name: "{userdesktop}\{#MyOldAppName}.lnk"; Tasks: desktopicon; Check: IsUntouchedShortcut('{userdesktop}\{#MyOldAppName}.lnk')

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "SsakKimchi.Capture"
Name: "{group}\제거"; Filename: "{uninstallexe}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "SsakKimchi.Capture"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyFileName}"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Code]
// 대상이 이번에 설치하는 실행 파일이고 실행 인수와 단축키가 없을 때만 True.
// 사용자가 손본 바로가기와 읽지 못한 바로가기는 남긴다.
// Shell.Application 은 한글 파일 이름을 시스템 언어와 상관없이 읽는다.
function IsUntouchedShortcut(Link: String): Boolean;
var
  Shell, Folder, Item, Shortcut: Variant;
  Path: String;
begin
  Result := False;
  Path := ExpandConstant(Link);
  if not FileExists(Path) then
    Exit;
  try
    Shell := CreateOleObject('Shell.Application');
    Folder := Shell.NameSpace(ExtractFileDir(Path));
    Item := Folder.ParseName(ExtractFileName(Path));
    Shortcut := Item.GetLink;
    Result := (CompareText(Shortcut.Path, ExpandConstant('{app}\{#MyAppExeName}')) = 0)
      and (Shortcut.Arguments = '') and (Shortcut.Hotkey = 0);
  except
    Log('바로가기를 읽지 못해 남깁니다: ' + Path);
  end;
end;

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "지금 실행"; Flags: nowait postinstall skipifsilent
