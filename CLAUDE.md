# 싹싹김치 캡처 — 프로젝트 가이드 (Claude Code용)

## 📌 메모리 규칙 (가장 중요)
**이 프로젝트의 모든 진행 상황 / 결정 사항 / 재개 정보는 항상 이 `CLAUDE.md` 파일에 누적 저장하세요.**

- `C:\Users\<user>\.claude\projects\...\memory\` 같은 auto-memory 시스템은 **사용하지 마세요.** PC 이동 시 안 따라감.
- 새 작업이 끝나면 아래 "현재 상태" + "작업 이력"에 한 줄 추가하고, 비-자명한 결정이 있으면 "비-자명한 결정 사항"에도 추가.
- 이 파일은 git에 커밋되어야 어느 PC에서 clone해도 그대로 작동. ✅ 2026-07-09: `.gitignore`의 `CLAUDE.md` 줄 제거 완료(원래 추적 중이라 커밋도 잘 되고 있었음) — 미결정 사항 해소.

---

## 프로젝트 개요
Windows PySide6 기반 캡처 + 녹화 + GIF + OCR + 색 추출 + 거리 측정 통합 도구.
도크 UI, Alt+1~9 한 손 단축키, ffmpeg 내장 + 하드웨어 인코딩(NVENC/QSV/AMF) 자동 선택.

**브랜드**: "싹싹김치" 패밀리의 캡처 도구 (`싹싹김치 캡처`). 내부 패키지/식별자는 `ssakkimchi`.
자매 제품 **OFFCUT STUDIO**(프리미어 컷편집 가속기)는 종료 광고에서 그대로 홍보 — 별개 브랜드라 유지.

**포지셔닝**: Mac Shottr/ScreenFloat 감성을 Windows에. 디자이너/프론트엔드용. ShareX 자동업로드/클라우드는 의도적으로 안 함.

**도크 구조**: 사진(부분/창/전체/스크롤) / 영상(GIF/녹화) / 도구(색상/측정/OCR) 3그룹.

---

## 빌드
```powershell
# 더블클릭 또는
package.bat
```
- 자동 흐름: ffmpeg 확보(`tools/ffmpeg-manifest.json` 고정 LGPL-3.0, 해시·GPL 검사) → PyInstaller → README.txt → ZIP → Inno Setup ISCC
- 산출물: `dist/Setup_SsakKimchiCapture_X.X.X.exe` (~86MB) + `dist/싹싹김치 캡처.zip` (~125MB)
- 요구: Python 3.11+, PyInstaller, (선택) Inno Setup 6 (`winget install JRSoftware.InnoSetup`)
- Inno Setup 위치: `%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe` (winget 설치 시)

---

## 핵심 파일
- `main.py` — 엔트리 (logging + single instance + SsakKimchiApp)
- `ssakkimchi/app.py` — 오케스트레이션. `quit()`에서 `_show_exit_ad()` hook
- `ssakkimchi/recording.py` — RecordingController + GIF 2-pass + Job Object
- `ssakkimchi/exit_ad.py` — 종료 팝업 배너 다이얼로그. 맨 위 **★배너 설정★ 블록**(`BANNER_ENABLED`/`BANNER_IMAGE`/`BANNER_URL`/`BANNER_TITLE`/`BANNER_SUBTITLE`/`BANNER_DESC`/`BANNER_BUTTON`/`BANNER_ACCENT`)만 고치면 배너 교체 가능. 이미지(`assets/promo/popup_exit.png`) 우선, 없으면 텍스트 카드. 기본값=OFFCUT STUDIO 홍보(자매 제품), 링크 `https://www.offcut.dev/`. 배너 그림과 링크는 앱에 구워 넣은 값만 쓰고 인터넷에서 받아 바꾸지 않음. `app.py._show_exit_ad`가 `BANNER_ENABLED` 확인 후 표시.
- `ssakkimchi/region_capture.py` — 단일 모니터 overlay (Qt6 듀얼모니터 이슈 회피용)
- `ssakkimchi/coords.py` — 물리↔논리 좌표 변환 헬퍼 (Win32/DWM/mss=물리, Qt=논리). 모니터 매칭은 원점 정렬+크기 검증 위상 방식
- `ssakkimchi/shell_utils.py` — `reveal_in_explorer()` (explorer `/select,` 공용 헬퍼)
- `ssakkimchi/hotkeys.py` + `ssakkimchi/hotkey_dialog.py` — pynput 기반 + 충돌 테스트 버튼
- `DEVELOPMENT_PLAN.md` — **개발 계획 & 작업 지시서** (Phase 1~4 + 백로그, 작업 ID 단위 지시/완료기준/검증 포함). 다음 작업 재개 시 이 문서부터 볼 것
- `ssakkimchi/win_job.py` — Windows Job Object (좀비 ffmpeg 방지)
- `ssakkimchi/logging_setup.py` — 5MB×3 rotate (`~/.ssakkimchi/logs/ssakkimchi.log`)
- `ssakkimchi/version.py` — VERSION 상수 (배포 시 수정)
- `build.spec` / `tools/installer.iss` / `tools/package.py` — 빌드 파이프라인
- `assets/` — `promo/popup_exit.png` 종료 배너, `brand/` 아이콘, `fonts/` Pretendard와 라이선스

---

## 비-자명한 결정 사항 (실수 방지)
- **Windows 전용으로 확정 (2026-07-09, 사용자 결정).** macOS 포팅 안 함 — 코어가 winreg/Win32/DWM/gdigrab 의존이라 맥에선 임포트조차 실패하고, 맥엔 Shottr 등 기존 강자가 있어 배포 가치도 없음. 맥이 필요해지면 이 repo와 무관하게 Swift/ScreenCaptureKit 네이티브 앱을 새로 만들기로 함. **이 repo에서 크로스플랫폼 추상화 작업 금지.**
- **자매 제품 OFFCUT STUDIO + `https://www.offcut.dev/`(종료 배너 링크)은 리브랜딩 대상 아님.** 종료 광고는 별개 브랜드인 OFFCUT STUDIO를 홍보하므로 그대로 둠. 캡처 앱 본체만 싹싹김치.
- **영역 선택 overlay는 모니터마다 창을 따로 띄움.** 가상 데스크톱 전체를 한 창으로 덮으면 Qt6가 mouse event 못 받음(BenQ 듀얼모니터 실측). `RegionCaptureOverlay`가 모니터별 `_ScreenSurface`를 관리하고, 선택은 끌기를 시작한 모니터 안에서만(좌표 clamp), 끝/취소는 모든 창을 함께 닫는다. 색 추출·거리 측정은 기존처럼 `active_screen_info()`로 커서 화면 1개만 덮는다.
- **GIF 변환은 `scale='min(720,iw)':-1`.** 작은 영역은 원본 크기를 유지하고 720보다 넓을 때만 줄인다(예전엔 330×130을 720×284로 확대).
- **앱 안 업데이트는 매크로·곡분석과 같은 방식(Ed25519 서명 목록).** `publisher_update.py`·`update_controller.py`·`installer_common.iss`·`tools/publisher_sign.py` 는 매크로와 바이트까지 같은 파일이다(고치면 세 앱 모두). 앱별 값은 `update_product.py` 한 곳에만(제품 `SsakSsakCapture`, 저장소 `ssakssak-capture`, 고정 자산 `Setup_SsakKimchiCapture.exe`, exe `싹싹김치 캡처.exe`). `PUBLIC_KEY` 는 비어 있어 지금은 공식 릴리스 페이지 열기만 한다. `cryptography` 는 서명 확인 때만 불러온다(시작 시 import 금지).
- **설치본 판별은 exe 옆 `unins???.exe`+`.dat` 짝.** 단일 실행 잠금은 `Local\<single_instance.INSTANCE_KEY>` Windows 뮤텍스(시험용 환경변수 `SSAK_CAPTURE_INSTANCE_KEY`)로, 설치 프로그램 `MyAppMutex` 와 같은 이름이어야 `/RELAUNCH` 때 앱 종료를 기다린다.
- **설치 프로그램은 루트 `installer.iss` 가 `tools/installer.iss` 와 `installer_common.iss` 를 함께 include.** 루트에서 컴파일해야 공용 파일의 상대 경로(LICENSE·assets·dist)가 맞는다. `tools/installer.iss` 는 앱 값/바로가기 보존 규칙/[InstallDelete]/[Icons]/[Registry]/[Code] 만, 공용은 [Setup]/[Code] 를 담당한다(그래서 `TestHarness` 로 공용 [Icons] 를 끈다). `dist/싹싹김치 캡처/keep-list.txt` 는 `tools/package.py` 가 PyInstaller 뒤 만든다.
- **업데이트 시작 거부 사유:** 녹화 중·GIF 변환 중·녹화 저장 중·스크롤 캡처 중(그 밖의 캡처 작업 포함)에는 시작/설치하지 않고 이유를 토스트로 알린다.
- **`Signal(Path, ...)`은 안 됨 → `Signal(object, ...)` 써야 함.** Qt는 Path 타입 모름.
- **`recording.stop()`은 데몬 스레드에서 `proc.wait()` 호출.** 동기 호출하면 UI 326ms 블록 (0.5ms로 600× 개선).
- **모든 ffmpeg Popen은 반드시 `win_job.assign_pid()` 호출.** 안 하면 부모 강제종료 시 좀비 ffmpeg 남음.
- **한글 경로 ffmpeg ANSI 이슈 회피**: 작업은 `%TEMP%/ssakkimchi_recording`에서, 끝나면 `shutil.move`로 최종 경로 이동.
- **단일 `RegionCaptureOverlay` 인스턴스 공유.** region/scroll/ocr/record/gif 5모드가 disconnect/connect 재연결로 같은 overlay 사용. `warnings.catch_warnings()`로 disconnect RuntimeWarning 억제.
- **인코더 우선순위**: `h264_nvenc > h264_qsv > h264_amf > h264_mf > libopenh264 > mpeg4`. LGPL 빌드라 libx264(GPL) 미사용. 시작 2초 내 ffmpeg 사망 시 다음 후보로 자동 재시도(`recording._on_tick`).
- **mpeg4 인자에 `-vtag xvid` 금지** — 최신 번들 ffmpeg가 MP4 컨테이너에서 거부해 녹화가 아예 실패 ("Tag xvid incompatible with mp4v", 2026-07 실측). v1.0.2까지는 이 잠재 버그 때문에 HW 인코더 없는 PC에서 녹화 전멸이었음.
- **좌표계: Win32/DWM/mss는 물리 픽셀, Qt는 논리 픽셀.** 변환은 반드시 `coords.py` 헬퍼로. `논리×dpr` 직접 계산은 배율 다른 보조 모니터에서 틀림. **Qt6 `QScreen.name()`은 GDI 장치명(`\\.\DISPLAY1`)이 아니라 모델명("BenQ GW2480 (1)")을 반환**(실측) → 이름 매칭 불가, coords.py는 원점 정렬+크기 검증 위상 매칭 사용.
- **PyInstaller 번들 시 `sys._MEIPASS`** 안에 `bin/ffmpeg.exe` + `assets/` 들어감. 개발 환경에선 프로젝트 루트 기준으로 찾도록 fallback 처리됨.
- **single_instance** 타임아웃: 200ms → 800ms × 3회 retry (시스템 부하 시 false negative 방지).
- **실행 중 설치 덮어쓰기 검증은 offscreen으로는 불가.** Inno Restart Manager가 앱 창에 종료 메시지를 보내야 하는데 offscreen 앱에는 창이 없고, 서로 다른 Windows 데스크톱 간 스레드 메시지도 닿지 않는다. 화면에 창을 띄우지 않고 검증하려면 앱과 설치 프로그램을 같은 숨은 Windows 데스크톱(`CreateDesktopW`)에서 띄운다.
- **새 사용자 기본 저장 폴더는 Windows 사진 폴더 아래 `싹싹캡처`.** `SHGetKnownFolderPath(FOLDERID_Pictures)`를 `KF_FLAG_DONT_VERIFY`로 읽어 실제 위치(OneDrive 이동 반영)를 얻고, 못 쓰면 예전 기본 폴더로 떨어진다. 이미 쓰던 사용자는 `settings.json`·`palette.json`·`recordings.json`·`~/.ssakkimchi/captures` 중 하나라도 `os.path.lexists`로 남아 있으면(끊긴 링크·junction 포함, 확인 실패 시도 기존) 예전 폴더를 그대로 쓴다(파일·폴더를 옮기지 않음). 새 사용자가 처음 고른 폴더는 `settings.json`의 `captures_dir`에 남겨 이후에도 유지한다. 설정 화면 표시는 `paths.display_folder()`가 사진 폴더만 조회하고 resolve 없이 `사진 > 싹싹캡처`처럼 보여 준다.

---

## 기본 단축키 (`ssakkimchi/actions.py`)
| 키 | 액션 |
|---|---|
| `Alt+1` | 부분 캡처 |
| `Alt+2` | 전체 캡처 |
| `Alt+3` | 창 캡처 |
| `Alt+4` | 스크롤 캡처 |
| `Alt+5` | 색 추출 |
| `Alt+6` | 거리 측정 |
| `Alt+7` | OCR |
| `Alt+8` | 화면 녹화 (시작/정지) |
| `Alt+9` | GIF 녹화 (시작/정지) |

---

## 사용자 데이터 위치
- 캡처 저장: 새 사용자는 Windows 사진 폴더 아래 `싹싹캡처`(OneDrive로 옮겼으면 그 위치, 못 쓰면 `~/.ssakkimchi/captures/`). 이미 쓰던 사용자는 `~/.ssakkimchi/captures/` 그대로 (도크 우클릭에서 변경 가능)
- 설정: `~/.ssakkimchi/settings.json`
- 로그: `~/.ssakkimchi/logs/ssakkimchi.log` (5MB × 3 rotate)
- 작업 임시: `%TEMP%/ssakkimchi_recording/` (한글 경로 회피용)

---

## ⏸ 현재 상태 (2026-12-20 기준)

**진행 중**: `DEVELOPMENT_PLAN.md` 기반 개선 작업.
- **v1.0.9 로컬 최종 검증 완료(미푸시·미태그·미릴리스).** 실제 배포/고정 이름 자산 첨부/공홈 반영은 사용자 승인 후 별도 작업.
- **Phase 1+2 완료 → v1.0.4 빌드·릴리즈 게시 완료 (2026-07-10).** 남은 것: 실기 테스트 2건(150% 배율 창 캡처, 듀얼모니터 창 캡처 마우스 이벤트 — HANDOFF.md), 종료 배너(사용자 제공 대기).
- Phase 3(핀/지연캡처/영역반복/자동실행), Phase 4(주석 에디터)는 미착수 — 지시서는 DEVELOPMENT_PLAN.md에 완비. 혼합 DPI 녹화 영역 한계는 백로그 B-8.

**완료**:
- 싹싹김치 리브랜딩 (7차) — 코드/빌드/문서/GitHub 링크 전면 교체, 내부 패키지 `offcut`→`ssakkimchi` 마이그레이션 없이 변경
- v1.0.2 인프라 (LGPL ffmpeg, THIRD_PARTY_LICENSES, 이슈 템플릿)
- 종료 광고 다이얼로그 (이미지 자동 인식, 없으면 텍스트 fallback) — OFFCUT STUDIO 홍보 유지
- `.gitignore` / `LICENSE` (싹싹김치 프리웨어, 2026-10-12 MIT에서 교체) / `README.md` / `CHANGELOG.md`
- **종료 팝업 배너 설정화 (9차)** — `exit_ad.py` 맨 위 ★배너 설정★ 블록(이미지/링크/문구/표시여부/색). 동작 검증 완료, 기본값은 OFFCUT STUDIO 유지. 실제 배너 이미지/링크는 사용자가 나중에 제공 예정 → [[HANDOFF.md]]

**GitHub repo**: https://github.com/gyqls051-arch/ssakssak-capture (Public) — 최신 릴리즈 **v1.0.4** (2026-07-10 게시).
**다운로드**: https://github.com/gyqls051-arch/ssakssak-capture/releases/download/v1.0.4/Setup_SsakKimchiCapture_1.0.4.exe
**공홈 게시됨 (2026-07-11)**: https://ssakssak-landing.vercel.app/capture.html — 릴리즈에 **버전 없는 고정 파일명 자산**(`Setup_SsakKimchiCapture.exe`, `SsakKimchiCapture_portable.zip`)을 추가로 올려서 공홈이 `releases/latest/download/<고정이름>` 으로 항상 최신을 가리킴. ⚠ **새 릴리즈 때마다 이 고정 이름 2개도 같이 첨부해야 공홈 링크가 안 깨짐** (공홈 HTML 수정 불필요). 공홈 소스: `../싹싹김치 공홈/` (git 아님, Vercel `ssakssak-landing`).

---

## 사용자 미완료 작업 (배포 전)
1. **종료 배너 이미지 + 링크** (사용자가 나중에 제공 예정) → `assets/exit_ad.png`(가로 1040px) 저장 + `exit_ad.py`의 `BANNER_URL`(싹싹김치 배너면 `BANNER_TITLE/SUBTITLE/DESC/BUTTON`도) 설정 → `package.bat` 재빌드 → 릴리즈 재첨부(`--clobber`). repo에 이미지 올리려면 `.gitignore`의 `assets/exit_ad.png` 줄 제거. 상세: [[HANDOFF.md]]
2. (참고) 배너 끄려면 `BANNER_ENABLED=False`. 클릭/버튼 없는 단순 배너는 `BANNER_URL=""`.
3. (선택) `assets/app.ico` — 다층 ICO. 추가 시 `build.spec`의 `EXE(icon=)` + `installer.iss`의 `SetupIconFile=` 양쪽에 경로 지정
4. (선택) README.md용 스크린샷 (도크 / 부분캡처 / ●REC pill)
5. ~~GitHub repo 생성 + push~~ ✅ 완료 (gyqls051-arch/ssakssak-capture, Public, 단일 커밋 `f39a3f2`)
6. ~~Releases + 설치파일 첨부~~ ✅ 완료 (v1.0.2, exe+포터블 ZIP)
7. ~~리브랜딩 후 재빌드~~ ✅ 완료. (단, `dist/`의 옛 `Setup_OffcutCapture_1.0.0/1.0.1.exe`는 수동 삭제 권장)

**테스트 미완료**:
- 본인 PC에서 리브랜딩 빌드 동작 확인 (트레이 툴팁/메뉴/종료 광고/`~/.ssakkimchi` 데이터 경로)
- 친구 PC에서 첫 설치 사이클 (SmartScreen → 설치 → 단축키 → 광고 → 제거)

---

## 작업 이력
- **1차** (2026-05-15): 부분캡처 NameError 픽스
- **2차** (2026-05-16): 듀얼모니터 Qt6 mouse event 이슈 → 단일 화면 overlay. 영상/GIF 녹화 추가 (NVENC 자동 + ●REC pill + Job Object 좀비 방지)
- **3차** (2026-05-16): 단축키 Ctrl+Shift→Alt 변경, 테스트/초기화 버튼, PrtSc 가로채기 옵션 메뉴
- **4차** (2026-05-17): 로그 시스템 + 진단 다이얼로그 + CHANGELOG + 버전 인프라
- **5차** (2026-05-17): Inno Setup 인스톨러 (v1.0.0, Setup_*.exe 86.4MB)
- **6차** (2026-05-17~18): v1.0.1 — 종료 광고 다이얼로그 + GitHub 배포 준비 (LICENSE/README/.gitignore/git init)
- **7차** (2026-06-24): **싹싹김치 리브랜딩** — `오프컷 캡쳐/OFFCUT`→`싹싹김치 캡처`(캡쳐→캡처 표준 맞춤법 통일), 패키지 `offcut/`→`ssakkimchi/`, 데이터 `~/.offcut`→`~/.ssakkimchi`, 클래스 `OffcutApp`→`SsakKimchiApp`, 단일인스턴스 키·`SSAKKIMCHI_DEBUG`·`ssakkimchi.log`·`ssakkimchi_recording`·exe `Setup_SsakKimchiCapture`까지 전면 교체. GitHub 저장소를 이전 계정에서 `gyqls051-arch/ssakssak-capture`로 이동. 자매 제품 **OFFCUT STUDIO** + `offcut.app`은 의도적으로 보존. `.bat` 실행 파일 2개도 rename. 마이그레이션 코드 없음(기존 `~/.offcut` 데이터는 새 경로에서 안 읽힘).
- **8차** (2026-06-24): **GitHub 공개 배포** — `gyqls051-arch/ssakssak-capture` Public repo 생성. 옛 OFFCUT 커밋 3개 제외하고 orphan 단일 커밋(`f39a3f2`, 작성자 gyqls051-arch noreply)으로 push, 옛 히스토리는 로컬 `backup-offcut-history`에 백업. Inno Setup(winget) 설치 후 `package.bat` 빌드 → `Setup_SsakKimchiCapture_1.0.2.exe`(85.6MB)+포터블 ZIP(125MB) → 릴리즈 **v1.0.2** 생성·첨부. 리브랜딩 당시 `gyqls051`로 잘못 적힌 README/문서/installer URL을 `gyqls051-arch`로 교정. (토큰 fine-grained PAT: repo 생성엔 Administration, push엔 Contents:write 권한 둘 다 필요했음.)
- **9차** (2026-06-24): **종료 팝업 배너 설정화** — `exit_ad.py`를 맨 위 ★배너 설정★ 블록(`BANNER_ENABLED/IMAGE/URL/TITLE/SUBTITLE/DESC/BUTTON/ACCENT`)으로 리팩터. 이미지/문구/링크/색/표시여부를 코드 수정 없이 교체 가능. `app.py._show_exit_ad`가 `BANNER_ENABLED` 확인 후 표시. 버튼 hover/pressed 색은 `_shade()`로 자동 음영. 오프스크린 스모크 테스트 통과. `assets/README.txt`도 새 방식으로 갱신. 실제 배너 이미지/링크는 사용자가 나중에 제공 예정. 작업 인계용 `HANDOFF.md` 추가.
- **10차** (2026-07-06~08): **전체 코드 리뷰 + DEVELOPMENT_PLAN.md + Phase 1 구현(v1.0.3 코드)** — 36모듈 전수 리뷰로 DPI/멀티모니터 좌표계 버그군 발견 → 작업 지시서 `DEVELOPMENT_PLAN.md` 작성(Phase 1~4+백로그). Phase 1 구현: `coords.py` 신설(물리↔논리, 위상 매칭), 창 캡처 DPI 이중 변환 수정, 전체 캡처=커서 모니터, SW 인코더 폴백 `h264_mf`→`libopenh264`→`mpeg4`+시작 2초 내 사망 시 자동 재시도, `shell_utils.reveal_in_explorer` 통일, grab None 가드, settings 원자적 저장, 핫키 실패 로그+토스트. **발견 2건**: ① Qt6 `QScreen.name()`은 모델명 반환이라 GDI 이름 매칭 불가 ② 기존 mpeg4 폴백의 `-vtag xvid`가 번들 ffmpeg에서 거부되어 v1.0.2는 HW 인코더 없는 PC에서 녹화 전멸(제거로 수정). 검증: py_compile 전체, 실모니터 coords 왕복 probe, 인코더 3종 실녹화 rc=0, 오프스크린 앱 조립 스모크 통과.
- **11차** (2026-07-08): **Phase 2 구현(v1.0.4 코드)** — F-1 부분캡처/OCR 프리즈 프레임(begin 시 화면 얼려 크롭 — hide 레이스 원천 제거, 딤은 선택 바깥 4조각 방식, grab 실패 시 라이브 폴백), F-2 색추출·거리측정 단일 모니터화(`capture_core.active_screen_info()` 공용화, 색 샘플링 coords 기반; 창 캡처는 가상 데스크톱 유지—실기 확인 대기), F-3 스크롤 스티칭 `_StitchWorker(QThread)`화+진행 토스트+quit 시 워커 정리, F-4 `ocr_result_dialog.py`(수정 가능 modeless 항상-위, 자동 복사 유지). 버전 1.0.4로 bump(1.0.3은 미배포 합본). 오프스크린 스모크(프리즈 크롭 크기/라이브 모드/스티칭 합성 프레임 300×400/다이얼로그/cancel 중복 호출) 전부 통과.
- **12차** (2026-07-09): **Windows 전용 확정 + 핸드오프 + v1.0.4 커밋** — macOS 포팅 검토 결과 "맥은 별도 네이티브 앱으로" 결정(비-자명 결정 참조). README에 Windows 전용 명시 + 인코더 설명 최신화, `.gitignore`의 `CLAUDE.md` 줄 제거(미결정 해소), `HANDOFF.md`를 v1.0.4 기준으로 전면 갱신. Phase 1+2 산출물 전체 커밋·푸시 (`69c9b96`, `90514c2`, `d3ae213`).
- **13차** (2026-07-09): **v1.0.4 빌드 + 기동 스모크** — ⚠ `tools/installer.iss`의 `MyAppVersion`이 하드코딩이라 버전 bump는 **version.py + installer.iss 2곳** 수정해야 함(실제로 걸림). `package.bat` 빌드 → `Setup_SsakKimchiCapture_1.0.4.exe`(90.8MB) + `SsakKimchiCapture_1.0.4_portable.zip`(131.9MB). 프로즌 빌드 8초 기동 스모크: "v1.0.4 starting → entering event loop" 확인 후 종료. `package.py`의 installer 로그가 옛 exe를 집던 glob 순서 문제도 수정(mtime 최신 우선). 사용자 승인 후 **릴리즈 v1.0.4 게시 완료** (2026-07-10, exe 90.8MB + portable zip 131.9MB 첨부 확인). ⚠ 세션 도중 gh 활성 계정이 다른 계정으로 바뀌어 push 403 발생 — `gh auth token --user gyqls051-arch` 인라인 토큰 방식으로 해결(HANDOFF 인증 메모 갱신).
- **14차** (2026-07-11): **싹싹김치 공홈에 캡처 정식 게시** — v1.0.4 릴리즈에 **버전 없는 고정 이름 자산** 2개 추가 업로드(`Setup_SsakKimchiCapture.exe`, `SsakKimchiCapture_portable.zip`) → 공홈은 `releases/latest/download/<고정이름>` 으로 연결(다운로더/플레이어와 같은 패턴, **새 릴리즈 때마다 고정 이름 자산도 같이 첨부할 것**). `../싹싹김치 공홈/`의 `capture.html`을 "준비 중"→정식 출시 페이지로 재작성(기능/단축키/설치법/포터블 링크), `index.html`에 캡처 카드 섹션+nav+히어로 문구 추가(동시 진행되던 다른 세션의 한글뷰어 섹션 보존). Vercel `ssakssak-landing` 프로덕션 배포 후 라이브 검증 완료. 공홈 README의 낡은 배포 안내(본계정 로그인 가정)도 현행화 — 현재 CLI는 gyqls051-arch 로그인 상태라 토큰 불필요.
- **15차** (2026-12-16): **배포 안전 보강** (브랜치 `overnight/20261216`, 미푸시) — v1.0.5 배포본과 이 PC의 `bin/ffmpeg.exe`가 실제로는 GPL 빌드였음. LGPL-3.0 `n9.1-7-gb19b76de55`로 교체하고 `tools/ffmpeg_guard.py`가 해시·GPL 옵션을 검사해 다르면 빌드 중단. ⚠ LGPL 빌드 구성에도 `--disable-libx264` 글자가 있으므로 `libx264` 문자열만으로 판정하면 안 됨. 공용 업데이트 모듈 1.1.0 동기화(`.gitattributes`의 `-text`로 바이트 유지), `update_dialog.py`로 원인+공식 릴리스 페이지 버튼 안내, 킬스위치 안내 연결. CI는 서명 값이 하나도 없으면 미서명 **초안**만 만들고 `version.json`을 올리지 않음. `winsdk`는 베타만 있어 `>=1.0`이면 설치 실패 → `1.0.0b10` 고정. 버전 bump는 version.py + installer.iss + version_info.txt **3곳**.
- **16차** (2026-12-17): **v1.0.9 (미공개)** — GPL 전용 Qt Virtual Keyboard 와 안 쓰는 Qt 부품을 `build.spec` `_DROP` 으로 빼고 이름을 싹싹캡처로 변경. ⚠ Inno 덮어 설치는 옛 파일을 안 지우므로, 배포에서 파일을 뺄 때는 `installer.iss` `[InstallDelete]` 에 정확한 경로를 함께 넣는다.
- **17차** (2026-12-20): **검토 FAIL 수정 (미푸시, 로컬 커밋)** — 설정에서 연 처음 안내를 설정 창 부모로 열어 모달 중에도 조작 가능, 1.0.9 이하가 적어 둔 상대 저장 경로는 작업 폴더 기준으로 이어 쓰고 절대 경로로 이관(쓸 수 없으면 실제 저장 위치 안내), CI Python 3.12.16 고정(CVE-2026-115557). 첫 사용 화면 5곳(안내 단축키 기본값 표시·미리보기 종류/시각·저장 실패 시 폴더 열기 유지·설정의 처음 안내 분리·종료 배너 닫기 확대)과 단축키 키 집합 중복 검사·PNG 임시 파일 저장도 함께 수정. 결과: `C:/Temp/ssak-finish/capture/FIX-1.md`.
- **18차** (2026-12-20): **재검토 FAIL 3건 수정 (미푸시, 로컬 커밋)** — 배포 Python은 3.12.10으로 되돌림(3.12.16은 Windows 설치본이 없고, 3.13.18은 source-only·3.13.17은 CVE 미수정), `requirements.txt`를 전이 의존성까지 버전·해시 고정하고 CI는 `pip install --require-hashes -r requirements.txt`(pip 자체 업그레이드 제거). PNG는 임시 파일에 쓴 뒤 Windows `os.rename`으로 최종 이름을 배타적으로 게시하고 충돌 시 새 이름으로 재시도. 설정 경로 이관은 같은 RLock 안에서 첫 상대 값이 그대로일 때만 쓰고, 재읽기 실패(`read_json_dict_or_none`)나 값 변경 시 건너뜀. 한계·3.14 이전 조건은 `docs/release.md`. 결과: `C:/Temp/ssak-finish/capture/FIX-2.md`.
- **19차** (2026-12-20): **저장 경로 잠금 수정 (미푸시, 로컬 커밋 `9234063`)** — 저장 폴더 확인·이관 준비를 설정 RLock 밖으로 옮겨, 느린 네트워크 경로나 잠긴 폴더 조회 동안 설정 저장/읽기가 함께 멈추지 않게 함. 결과: `C:/Temp/ssak-finish/capture/FIX-3.md`.
- **20차** (2026-12-20): **설치 바로가기 보존 + v1.0.9 최종 로컬 검증 (미푸시, 로컬 커밋 `213fd75`)** — Inno `[InstallDelete]`의 바탕화면 링크 정리를 `desktopicon` 작업 선택 때만 적용하고, 같은 이름이라도 우리가 만든 링크가 아니면 덮지 않게 `[Icons]`에 `IsOurShortcutOrMissing` 검사 추가. 전체 pytest 598 passed/19 skipped, Python 3.12.10 해시 고정 venv 빌드, 빌드 exe 숨김 스모크 2회, 시험 AppId 설치 행렬(신규/재설치/구형식 덮어쓰기/실행 중 덮어쓰기/제거 후 데이터 보존) 통과. 실행 중 덮어쓰기는 앱과 설치 프로그램을 같은 숨은 데스크톱에서 띄워 검증. 최종 증거: `C:/Temp/ssak-finish/capture/FINAL.md`.
- **21차** (2026-12-20): **화면 마무리 3건 (미푸시, 로컬 커밋)** — 도크 세로·가로 끝에 접기와 구분선으로 나눈 X(끄기) 단추(툴팁 `싹싹캡처 끄기`, 기존 종료 경로·녹화 확인·종료 배너 그대로), 처음 안내를 제목 `이렇게 쓰면 돼요`·단축키 4개 키 모양·복사/저장 안내·저장 폴더 열기·`끌 때는 도크의 X`·`시작하기`로 축약(겹침 설명은 단축키 설정 창에 추가), 새 사용자 기본 저장 폴더를 Windows 사진 폴더 아래 `싹싹캡처`로(기존 사용자 폴더·파일 불변, 설정 화면 `사진 > 싹싹캡처`). 결과: `C:/Temp/ssak-finish/capture/POLISH.md`.
- **22차** (2026-12-20): **검토-4 지적 3건 수정 (미푸시, 로컬 커밋)** — 기존 사용자 판단에 `recordings.json` 추가·`os.path.lexists`(끊긴 junction 포함, 오류 시 기존) 사용, 끊긴 예전 captures junction에서 `get_captures_dir`가 예외 없이 그 경로를 돌려주게 함. 사진 폴더는 `KF_FLAG_DONT_VERIFY`로만 읽고 바탕 화면·문서·다운로드 조회 제거, 표시는 resolve 없이 `relative_to`. Inno `[Icons]`의 미리 펼친 경로를 `IsOurShortcutPath`로 넘겨 `ExpandConstant` 한 번만 하게 함. 결과: `C:/Temp/ssak-finish/capture/POLISH.md` 끝.
- **23차** (2026-12-20): **실제 화면 시험 지적 2건 수정 (미푸시, 로컬 커밋)** — 영역 선택을 모든 모니터 창으로(끌기 시작 모니터에서 캡처·모니터 안 clamp·어느 창에서든 Esc/우클릭 시 전체 닫힘·혼합 DPI/음수 좌표/세로), 녹화 중 `exclude_from_capture` 실패 시 어느 화면이든 녹화 영역과 겹치면 열지 않도록 강화. GIF는 720 초과일 때만 줄임. 결과: `C:/Temp/ssak-finish/capture/MULTI.md`.
- **23차-2** (2026-12-20): **다중 모니터 재검토 FAIL 3건 수정 (미푸시, 로컬 커밋 `143ad5a`)** — 선택 창 begin/확정 예외·창 닫기·앱 종료에도 모든 창과 프레임을 정리하고 취소 신호; 녹화 중 제외 실패 보조 모니터는 창을 띄우지 않음. `MULTI.md` 끝에 5줄 추가.
- **24차** (2026-12-20): **앱 안 업데이트 이식 (미푸시, 로컬 커밋)** — 매크로와 같은 `publisher_update.py`·`update_controller.py`·`installer_common.iss`·`tools/publisher_sign.py`, 앱 값 `update_product.py`, 공개키 비움(공식 페이지 열기). 설치판+서명 목록일 때만 "지금 업데이트"; 녹화/GIF 변환/저장/스크롤 캡처 중 거부 사유; 기존 안내 배치·7일 안 보기·버전 건너뛰기·토글 유지. `tools/package.py` 가 keep-list·서명 부품 검사, `requirements.txt` 해시 고정과 라이선스 추가. 결과: `C:/Temp/ssak-finish/capture/UPDATE.md`.

---

## 측정된 성능 (BenQ 1920×1080 ×2, NVENC)
- 1080p30 녹화: ~390 kbps (조용한 화면), 30fps 일정, frame drop 0
- stop latency: 326ms → UI 블록 0.5ms (비동기화)
- GIF 변환: 3s→0.65s, 6s→0.99s, 12s→1.76s
- 좀비 ffmpeg: Job Object 적용 후 0개 (적용 전 1개)
