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

## 배포 Python 3.12.10 — 확인한 근거와 남은 한계 (2026-12-20)

- **Windows 설치본이 있는 버전을 고름.** 그날의 `actions/python-versions` `versions-manifest.json`(SHA-256 `a6f763c8223348795aaf16040f39a0e9e16485fdf9563d17886a0e6df3dfd786`)을 확인했다. `win32`/`x64` 항목이 있는 3.12는 3.12.10이 마지막이고, 3.12.16은 `linux`/`rhel`만 있다. `Windows2025` 러너 이미지의 Python 캐시도 3.12.10이다. 3.13은 3.13.18이 CVE-2026-115557 수정판이지만 Windows 설치본이 없는 source-only 릴리스이고, `win32`가 있는 3.13.17은 CVE 미수정이다. `requirements.txt`의 모든 패키지는 3.12 `win_amd64` 휠로 설치된다(CI는 `--require-hashes`).
- **남은 한계.** 3.12.10은 CVE-2026-115557(손상된 eMudhra 중간 CA를 Python `ssl`이 거부하지 못함)의 수정이 없다. 이 앱에서 Python `ssl`은 업데이트 확인(`version.json`)과 GitHub API·업데이트 파일 다운로드에 쓰인다. 손상된 CA를 쓰는 중간자 공격이 있으면 가짜 업데이트 알림이나 중단(killswitch) 표시는 가능하다. 그러나 설치는 GitHub 릴리스 digest, 현재 실행 파일과 같은 Authenticode 서명, SHA-256 검증을 모두 통과해야 하므로 서명 키 없이는 코드를 실행할 수 없다. 빌드 때의 `pip` 설치는 버전·해시를 고정한 `requirements.txt`를 `--require-hashes`로 받아 보호한다.
- **다음에 옮길 조건.** `winsdk==1.0.0b10`은 cp313·cp314 Windows 휠이 없고(sdist만 있음), `PySide6`는 3.15 미만만 지원한다. `winsdk`를 대신할 winrt 계열 패키지를 확인한 뒤 3.14.10 이상(CVE 수정, `win32` x64 제공)으로 옮긴다. 이번에는 3.14로 옮기지 않는다.
