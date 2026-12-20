; 싹싹캡처 앱별 값과 섹션. 루트 installer.iss 가 이 파일과 installer_common.iss 를 함께 include 한다.
; 바로가기 보존 규칙(IsOurShortcut/IsOurShortcutOrMissing), 옛 Qt 부품 정리, AppId, 공개 파일 이름은 그대로 둔다.
; ※ 한글이 깨지지 않도록 이 파일은 UTF-8(BOM)으로 저장한다.

#ifndef MyAppVersion
#define MyAppVersion "1.0.11"
#endif
; 시험용 설치는 실제 앱과 겹치지 않도록 앱 ID·이름·설치 폴더·바로가기·잠금 이름을 모두 다르게 쓴다.
; 시험 앱은 SSAK_CAPTURE_INSTANCE_KEY 로 같은 잠금 이름을 쓴다.
#ifdef TestBuild
  #define MyAppName "싹싹캡처 시험"
  #define MyOldAppName "싹싹김치 캡쳐 도구 시험"
  #define MyFileName "싹싹김치 캡처 시험"
  #define MyDirName "SsakKimchiCapture-Test"
  #define MyAppId "{{6A1B2C3D-4E5F-4A6B-8C7D-9E0F1A2B3C4D}"
  #define MyOutputBaseFilename "Setup_SsakKimchiCapture_Test"
  #define MyAppUserModelID "SsakKimchi.Capture.Test"
  #define MyAppMutex "Local\SSAKKIMCHI_CAPTURE_SINGLE_INSTANCE_v1_Test"
  #define MySettingsDirName "SsakSsakCapture-Test"
#else
; 화면에 보이는 이름. 파일 속성의 제품 이름도 이 값과 같아야 한다(tools/check_versions.py).
#define MyAppName "싹싹캡처"
; 1.0.8 설치본이 만든 시작 메뉴 폴더·바로가기 이름. 1.0.7 까지의 이름은 아래 MyFileName 과 같다.
#define MyOldAppName "싹싹김치 캡쳐 도구"
; 설치 폴더, 실행 파일, 자동 실행 등록에 쓰는 예전 이름. 바꾸면 업데이트가 끊기거나 두 벌이 된다.
#define MyFileName "싹싹김치 캡처"
#define MyDirName "싹싹김치 캡처"
; DefaultDirName={userpf}\{#MyFileName}  (공용 installer_common.iss 는 {autopf}\{#MyDirName}; PrivilegesRequired=lowest 라 같은 경로)
; AppId 는 앱 고유 식별자. 한 번 정한 뒤 바꾸지 않는다(바꾸면 업데이트가 아니라 별도 앱으로 설치된다).
; AppId={{B7A4F5E2-9C2D-4B1A-8E3F-1F2A3B4C5D6E}
#define MyAppId "{{B7A4F5E2-9C2D-4B1A-8E3F-1F2A3B4C5D6E}"
#define MyOutputBaseFilename "Setup_SsakKimchiCapture_" + MyAppVersion
#define MyAppUserModelID "SsakKimchi.Capture"
; 앱 안 업데이트 때 설치 프로그램이 앱 종료를 기다리는 단일 실행 잠금 이름(single_instance.INSTANCE_KEY 앞에 Local\).
#define MyAppMutex "Local\SSAKKIMCHI_CAPTURE_SINGLE_INSTANCE_v1"
; 공용 제거 확인 문구에 쓰는 이름. 캡처 설정은 ~/.ssakkimchi 에 있어 이 폴더를 지우지 않는다.
#define MySettingsDirName "SsakSsakCapture"
#endif

; VersionInfoProductName={#MyAppName}
#define MyAppPublisher "싹싹김치"
#define MyAppURL "https://github.com/gyqls051-arch/ssakssak-capture"
#define MyRepoURL "https://github.com/gyqls051-arch/ssakssak-capture"
#define MyAppExeName "싹싹김치 캡처.exe"
#define MyDistDir "싹싹김치 캡처"
#define SourceDir "dist\싹싹김치 캡처"
#define MyDataName "기록"
; 공용 installer_common.iss 의 작업·바로가기·실행 섹션을 끄고 이 앱의 바로가기 보존 규칙을 쓴다.
#define TestHarness

[Setup]
; 공용 installer_common.iss 에 없는 앱별 설치 화면 값만 둔다.
DefaultGroupName={#MyAppName}
WizardImageFile=tools\installer-art\inno-side-*.bmp
WizardSmallImageFile=tools\installer-art\inno-small-*.bmp

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 바로가기 만들기"; GroupDescription: "추가 작업:"; Flags: unchecked
Name: "autostart"; Description: "Windows 시작 시 자동 실행"; GroupDescription: "추가 작업:"; Flags: unchecked

[Files]
Source: "dist\{#MyDistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs uninsneveruninstall
; 라이선스/문서 — LGPL 의무 충족 (번들된 ffmpeg, PySide6 등의 라이선스 텍스트 보존)
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall
Source: "THIRD_PARTY_LICENSES.md"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall
Source: "CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall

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
; 옛 시작 메뉴 폴더(싹싹캡처\싹싹캡처, 싹싹김치 캡처\..., 싹싹김치 캡쳐 도구\...)의 바로가기는
; 이 앱을 가리킬 때만 지우고, 남은 것이 없을 때만 폴더를 지운다.
Type: files; Name: "{group}\{#MyAppName}.lnk"; Check: IsOurShortcut('{group}\{#MyAppName}.lnk')
Type: files; Name: "{group}\{#MyFileName}.lnk"; Check: IsOurShortcut('{group}\{#MyFileName}.lnk')
Type: files; Name: "{group}\{#MyOldAppName}.lnk"; Check: IsOurShortcut('{group}\{#MyOldAppName}.lnk')
Type: files; Name: "{group}\제거.lnk"; Check: IsOurShortcut('{group}\제거.lnk')
Type: dirifempty; Name: "{group}"
Type: files; Name: "{autoprograms}\{#MyFileName}\{#MyFileName}.lnk"; Check: IsOurShortcut('{autoprograms}\{#MyFileName}\{#MyFileName}.lnk')
Type: files; Name: "{autoprograms}\{#MyFileName}\제거.lnk"; Check: IsOurShortcut('{autoprograms}\{#MyFileName}\제거.lnk')
Type: dirifempty; Name: "{autoprograms}\{#MyFileName}"
Type: files; Name: "{autoprograms}\{#MyOldAppName}\{#MyOldAppName}.lnk"; Check: IsOurShortcut('{autoprograms}\{#MyOldAppName}\{#MyOldAppName}.lnk')
Type: files; Name: "{autoprograms}\{#MyOldAppName}\제거.lnk"; Check: IsOurShortcut('{autoprograms}\{#MyOldAppName}\제거.lnk')
Type: dirifempty; Name: "{autoprograms}\{#MyOldAppName}"
; 옛 이름의 바탕화면 바로가기도 이 앱을 가리킬 때만 지운다.
Type: files; Name: "{userdesktop}\{#MyFileName}.lnk"; Check: IsOurShortcut('{userdesktop}\{#MyFileName}.lnk'); Tasks: desktopicon
Type: files; Name: "{userdesktop}\{#MyOldAppName}.lnk"; Check: IsOurShortcut('{userdesktop}\{#MyOldAppName}.lnk'); Tasks: desktopicon

[Icons]
; 시작 메뉴에는 폴더 없이 바로가기 하나만 둔다.
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "SsakKimchi.Capture"; Check: IsOurShortcutOrMissing('{autoprograms}\{#MyAppName}.lnk')
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "SsakKimchi.Capture"; Tasks: desktopicon; Check: IsOurShortcutOrMissing('{userdesktop}\{#MyAppName}.lnk')

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyFileName}"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Code]
// 이 앱은 현재 사용자용으로만 설치한다(공용 설치 규칙은 이미 설치된 앱을 현재 사용자 기록에서만 찾는다).
// 옛 판을 "모든 사용자용"으로 설치한 PC 에서는 새 Setup 이 그 설치를 못 찾아 두 벌이 되거나 막히므로, 먼저 제거하라고 알리고 멈춘다.
procedure InitializeWizard();
var
  Key: String;
begin
  // 공용 UninstallRegistryKey 함수는 이 파일 뒤(installer_common.iss)에 있어 여기서 부를 수 없다. 같은 이름 규칙을 그대로 쓴다.
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + ExpandConstant('{#MyAppId}_is1');
  if RegKeyExists(HKLM32, Key) or RegKeyExists(HKLM64, Key) then
  begin
    SuppressibleMsgBox('싹싹캡처가 이미 "모든 사용자용"으로 설치되어 있어요.' + #13#10 + #13#10 +
      '새 판은 현재 사용자용으로만 설치돼요. Windows 설정 > 앱에서 싹싹캡처를 먼저 제거한 뒤 이 설치 파일을 다시 실행해 주세요.' + #13#10 +
      '설정과 캡처한 파일은 제거해도 지워지지 않아요.', mbInformation, MB_OK, IDOK);
    Abort;
  end;
end;

// 이 앱의 실행 파일(또는 이 앱 폴더의 제거 프로그램)을 가리키고 실행 인수와 단축키가 없을 때만 True.
// 사용자가 다른 프로그램으로 바꾼 바로가기와 읽지 못한 바로가기는 남긴다.
// Shell.Application 은 한글 파일 이름을 시스템 언어와 상관없이 읽는다.
// Path는 이미 펼친 경로다. 실제 폴더 이름에 든 중괄호를 다시 펼치지 않는다.
function IsOurShortcutPath(Path: String): Boolean;
var
  Shell, Folder, Item, Shortcut: Variant;
  Target, TargetName: String;
begin
  Result := False;
  if not FileExists(Path) then
    Exit;
  try
    Shell := CreateOleObject('Shell.Application');
    Folder := Shell.NameSpace(ExtractFileDir(Path));
    Item := Folder.ParseName(ExtractFileName(Path));
    Shortcut := Item.GetLink;
    if (Shortcut.Arguments <> '') or (Shortcut.Hotkey <> 0) then
      Exit;
    Target := Shortcut.Path;
    TargetName := ExtractFileName(Target);
    if CompareText(Target, ExpandConstant('{app}\{#MyAppExeName}')) = 0 then
      Result := True
    else if CompareText(ExtractFileDir(Target), ExpandConstant('{app}')) = 0 then
      Result := (CompareText(ExtractFileName(Path), '제거.lnk') = 0)
        and (Pos('unins', LowerCase(TargetName)) = 1)
        and (CompareText(ExtractFileExt(TargetName), '.exe') = 0);
  except
    Log('바로가기를 읽지 못해 남깁니다: ' + Path);
  end;
end;

function IsOurShortcut(Link: String): Boolean;
begin
  Result := IsOurShortcutPath(ExpandConstant(Link));
end;

function IsOurShortcutOrMissing(Link: String): Boolean;
var
  Path: String;
begin
  Path := ExpandConstant(Link);
  Result := (not FileExists(Path)) or IsOurShortcutPath(Path);
end;

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "지금 실행"; Flags: nowait postinstall skipifsilent
