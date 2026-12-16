# HANDOFF — 싹싹김치 캡처

> 작업 인계 문서. 마지막 갱신: 2026-12-16
> 프로젝트 전체 가이드는 [CLAUDE.md](CLAUDE.md), 작업 지시서는 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 참고. 이 문서는 "지금 상태 + 다음 할 일"만.

## 한 줄 요약
**최신 공개 버전: v1.0.8** (2026-12-16) — https://github.com/gyqls051-arch/ssakssak-capture/releases/tag/v1.0.8 · 바뀐 점은 [CHANGELOG.md](CHANGELOG.md), 공개 순서는 [docs/release.md](docs/release.md)

이전: v1.0.4 빌드·릴리즈와 싹싹김치 공홈 게시 완료.
DPI/멀티모니터 버그 수정 + 인코더 폴백 업그레이드 + 프리즈 프레임 캡처 (계획서 Phase 1+2).
**Windows 전용으로 확정** — macOS 작업 금지 (CLAUDE.md 비-자명 결정).
👉 **다음 할 일: ① 실기 테스트 2건(아래), ② 기능 개발은 계획서 Phase 3부터**

## 🌐 공홈 게시 (2026-07-11)
- 라이브: https://ssakssak-landing.vercel.app/capture.html (+ 메인에 캡처 카드 섹션)
- 공홈 다운로드 버튼은 `releases/latest/download/` + **버전 없는 고정 파일명** 사용:
  `Setup_SsakKimchiCapture.exe` / `SsakKimchiCapture_portable.zip`
- ⚠ **새 릴리즈 게시 때마다 이 고정 이름 자산 2개도 같이 첨부할 것** (버전 파일명 자산과 별도로). 안 그러면 `latest` 링크가 새 릴리즈에서 404. 공홈 HTML은 수정 불필요.
  ```
  cd dist && cp Setup_SsakKimchiCapture_X.Y.Z.exe Setup_SsakKimchiCapture.exe && cp SsakKimchiCapture_X.Y.Z_portable.zip SsakKimchiCapture_portable.zip
  GH_TOKEN=$(gh auth token --user gyqls051-arch) gh release upload vX.Y.Z Setup_SsakKimchiCapture.exe SsakKimchiCapture_portable.zip --clobber
  ```
- 공홈 소스: `../싹싹김치 공홈/` (별도 폴더, Vercel `ssakssak-landing`). 배포법은 그 폴더 README 참고.

---

## ✅ 완료된 것 (누적)

- **배포됨 (v1.0.2)**: GitHub Public repo + 릴리즈. https://github.com/gyqls051-arch/ssakssak-capture
- **v1.0.4 코드 (2026-07-08, 커밋됨·미배포)** — 상세는 [CHANGELOG.md](CHANGELOG.md)와 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) Phase 1·2 노트:
  - 창 캡처 DPI 이중 변환 수정 (125~150% 배율 모니터에서 어긋나던 P0 버그) — 신규 `ssakkimchi/coords.py`
  - **mpeg4 폴백의 `-vtag xvid` 제거** — v1.0.2는 HW 인코더 없는 PC에서 녹화가 아예 실패하던 잠재 버그였음
  - SW 인코더 폴백 `h264_mf → libopenh264 → mpeg4` + 시작 2초 내 사망 시 자동 재시도
  - 부분 캡처/OCR 프리즈 프레임 (딤/테두리 유입 레이스 제거), 색/거리 오버레이 단일 모니터화
  - 스크롤 스티칭 워커 스레드화 (UI 프리즈 해소), OCR 결과 확인 창, 전체 캡처=커서 모니터 등
- **종료 팝업 배너 설정화**: `ssakkimchi/exit_ad.py` 맨 위 ★배너 설정★ 블록. 기본값 = OFFCUT STUDIO 홍보.

---

## ⏭️ 다음 할 일 1 — 실기 테스트 (v1.0.4는 이미 배포됨 — 문제 발견 시 패치 릴리즈)

DEVELOPMENT_PLAN.md §8 매트릭스 중 자동화로 검증 못 한 2건:
- Windows 배율을 **150%로 바꿔서** 창 캡처 정확성 (이번 수정의 핵심 검증 — 끝나면 배율 원복)
- 듀얼모니터에서 **창 캡처** 마우스 이벤트 (유일하게 가상 데스크톱 오버레이 유지한 기능 — 문제 시 계획서 F-2 지시 3)
- (여유 되면) 부분 캡처 결과 가장자리 픽셀, HW 인코더 임시 차단 후 h264_mf 녹화

빌드+기동 스모크는 완료됨 (프로즌 빌드 v1.0.4 "entering event loop" 확인, 2026-07-09).
⚠ 버전을 올릴 곳과 공개 순서는 [docs/release.md](docs/release.md). 빠뜨리면 `tools/check_versions.py`가 실패한다.

## ⏭️ 다음 할 일 2 — 종료 배너를 바꿀 때

1. **이미지**: 지금 배너는 `assets/promo/popup_exit.png` (720×540, 2026-12-16 확정). 바꾸려면 같은 이름으로 덮어쓴다.
2. **링크**: `ssakkimchi/exit_ad.py` 맨 위에서 `BANNER_URL = "<받은 링크>"`.
   - 싹싹김치 자체 배너로 갈 거면 `BANNER_TITLE / BANNER_SUBTITLE / BANNER_DESC / BANNER_BUTTON / BANNER_ACCENT` 도 수정.
   - 배너 끄려면 `BANNER_ENABLED = False`. 클릭/버튼 없는 단순 배너는 `BANNER_URL = ""`.
   - 배너 그림과 링크는 앱에 구워 넣는 값만 쓴다. 인터넷에서 `promo.json`이나 그림을 받아 바꾸는 길을 다시 만들지 않는다.
3. 재빌드 → 릴리즈 재첨부(`gh release upload vX.Y.Z <exe> --clobber`). 상세는 [docs/exit-banner.txt](docs/exit-banner.txt).

## 📌 확정된 방향 (뒤집지 말 것)

- **Windows 전용.** macOS 포팅/크로스플랫폼 추상화 금지 — 맥은 필요 시 Swift/ScreenCaptureKit로 별도 앱 (이 repo 무관). 근거: 코어가 winreg/Win32/DWM/gdigrab 의존 + 맥엔 Shottr 등 기존 강자.
- 이후 기능 개발은 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) Phase 3(핀/지연 캡처/영역 반복/자동 실행) → Phase 4(주석 에디터) 순.

---

## 🛠️ 빌드 / 배포 환경 메모 (이 PC 기준)
- Python 3.11+, **PyInstaller 6.20**, **PySide6 6.11** (설치됨).
- **Inno Setup**: `%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe` (winget으로 설치됨). 없으면 `winget install JRSoftware.InnoSetup`.
- `bin/ffmpeg.exe`는 `tools/ffmpeg-manifest.json`에 고정한 **LGPL-3.0 빌드**만 허용. 다르면 `package.py`가 새로 받아 검증하고, GPL이면 빌드 중단. (2026-12-16: 이전 로컬 파일은 LGPL로 적혀 있었지만 실제로는 GPL 빌드였음)
- 빌드 한 방: `package.bat` (= `python tools/package.py`). PyInstaller→ZIP→Inno 순.

## 🔑 git / GitHub 인증 메모
- `origin` = `https://github.com/gyqls051-arch/ssakssak-capture.git`
- 커밋 작성자(이 repo 한정): `user.name=gyqls051-arch`, `user.email=284581949+gyqls051-arch@users.noreply.github.com`
- gh keyring에 계정이 여러 개 로그인돼 있고 **활성 계정이 수시로 바뀜**. 활성 계정이 다르면 push가 403.
- **확실한 방법 (전역 계정 안 건드림)**:
  - push: `TOKEN=$(gh auth token --user gyqls051-arch) && git push "https://x-access-token:${TOKEN}@github.com/gyqls051-arch/ssakssak-capture.git" main:main`
  - gh 명령: `GH_TOKEN=$(gh auth token --user gyqls051-arch) gh release ...`
- 옛 OFFCUT 히스토리: 로컬 브랜치 `backup-offcut-history` 에 보존 (원격엔 없음).

## 🔒 보안
- 릴리즈 작업에 쓴 **개인 액세스 토큰(PAT)은 사용 후 폐기(revoke)** 권장.

---

## 📍 핵심 위치
| 무엇 | 어디 |
|---|---|
| 작업 지시서 (다음 작업은 여기부터) | `DEVELOPMENT_PLAN.md` |
| 배너 설정 | `ssakkimchi/exit_ad.py` 맨 위 ★배너 설정★ |
| 좌표 변환 (DPI/멀티모니터) | `ssakkimchi/coords.py` |
| 인코더 선택/폴백 | `ssakkimchi/ffmpeg_runtime.py` |
| 버전 상수 | `ssakkimchi/version.py` |
| 빌드 파이프라인 | `build.spec` / `tools/installer.iss` / `tools/package.py` |
| 프로젝트 전체 가이드 | `CLAUDE.md` |
