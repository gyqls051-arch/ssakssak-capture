# 공개 순서

`version.json`은 이미 설치된 앱이 읽습니다. 새 설치 파일이 공개된 뒤 **맨 마지막에** 바꿉니다. 먼저 바꾸면 받을 파일이 없는 버전을 알리게 됩니다.

1. **버전 올리기.** 아래를 같은 번호로 바꿉니다.
   - `ssakkimchi/version.py`: `VERSION`, `BUILD_DATE`
   - `tools/installer.iss`: `MyAppVersion`
   - `version_info.txt`: `filevers`, `prodvers`, `FileVersion`, `ProductVersion`
   - `CHANGELOG.md`: "다음 버전" 제목을 새 번호와 날짜로
2. **확인.** `python tools/check_versions.py`와 전체 시험(`python -m pytest tests`)을 돌립니다. 한 곳이라도 빠지면 검사가 실패하고, `package.bat`도 시작하지 않습니다.
   - ffmpeg를 쓰는 시험까지 돌리려면 먼저 `python -c "import sys; sys.path.insert(0, 'tools'); from pathlib import Path; from ffmpeg_guard import ensure_ffmpeg; ensure_ffmpeg(Path('bin/ffmpeg.exe'))"` 로 검증된 번들 ffmpeg를 `bin/ffmpeg.exe`에 받은 뒤 `python -m pytest tests`를 실행합니다.
3. **빌드해서 켜 보기.** `package.bat` → `dist/`의 설치 파일을 설치하고 캡처와 녹화를 한 번씩 해 봅니다.
4. **main에 합치고 태그 올리기.** `v1.2.3`처럼 버전과 같은 이름이어야 합니다. GitHub Actions가 다시 빌드합니다.
5. **공개.**
   - 서명 값이 모두 있으면 Actions가 릴리스를 공개하고 `version.json`까지 바꿉니다. 6번은 확인만 합니다.
   - 서명 값이 없으면 **공개되지 않은 초안**만 생깁니다. 설치 파일을 확인하고 직접 공개합니다. 공홈이 쓰는 `Setup_SsakKimchiCapture.exe`와 `SsakKimchiCapture_portable.zip`도 붙어 있어야 합니다.
6. **`version.json` 바꾸기.** 공개한 릴리스에서 설치 파일을 내려받아 그 파일의 SHA-256을 씁니다. 내 PC에서 만든 파일은 해시가 다릅니다.
   - `latest_version`, `release_tag`, `sha256`, `release_notes`
   - `python tools/check_versions.py --published <내려받은 Setup_SsakKimchiCapture_1.2.3.exe>`가 통과하면 main에 올립니다.
7. **공개 뒤 확인.** 이전 버전 앱에서 설정 → "지금 확인"을 눌러 새 버전 안내가 나오는지 봅니다.

제품 이름은 `싹싹캡처` 하나로 통일되어 있고(`ssakkimchi/tokens.py` · `version_info.txt` · `tools/installer.iss` · `.github/workflows/release.yml`), `python tools/check_versions.py`가 서로 같은지 확인합니다. 설치 ID, 실행 파일 이름(`싹싹김치 캡처.exe`)은 바꾸지 않습니다. 설치된 앱의 업데이트가 끊깁니다.

## 배포 Python 3.12.16

Windows x64 릴리스는 [python-build-standalone 20261215](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)의 고정된 CPython 3.12.16을 사용합니다. 이 버전은 CVE-2026-115557 수정이 포함됩니다. 릴리스 작업은 다운로드의 SHA-256을 확인한 뒤에만 풉니다. 실행한 인터프리터 버전과 번들 라이선스 전문도 고정 파일과 대조합니다. CPython 3.12용 Windows 휠의 해시 고정, 설치 파일 서명·빌드 증명, 미서명 초안의 공개 차단은 동일합니다.
