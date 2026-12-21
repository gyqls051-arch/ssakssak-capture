# Third-Party Licenses

싹싹캡처 빌드 산출물에는 아래 제3자 소프트웨어가 포함되거나 함께 배포됩니다.
본 앱은 [싹싹김치 프리웨어 라이선스](LICENSE)로 배포하며, 아래 컴포넌트들은 각자의 라이선스 조건에 따릅니다.

---

## 1. Python 런타임 및 표준 라이브러리

- **라이선스**: Python Software Foundation License (PSF-2.0)
- **버전**: CPython 3.12.16
- **전문**: 동봉된 `licenses/PSF-2.0.txt`(Windows 배포본의 추가 조건 포함), `licenses/PYTHON-INCORPORATED.txt`(함께 든 구성요소)
- **소스**: https://www.python.org/ftp/python/3.12.16/Python-3.12.16.tar.xz
- **Windows 런타임**: [python-build-standalone 20261215](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215), 배포본 전문은 licenses/PYTHON-RUNTIME-DISTRIBUTION.txt.
- **출처**: https://www.python.org/
- **포함 방식**: PyInstaller가 Python 인터프리터와 표준 라이브러리를 인스톨러에 동적 포함

---

## 2. PySide6 · shiboken6 (Qt for Python) 와 Qt 6 런타임

- **라이선스**: LGPL-3.0-only (공급자 표기 `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only` 중 LGPL-3.0 선택). 별도의 Qt 예외 조항은 적용하지 않습니다.
- **전문**: 동봉된 `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt`
- **저작권**: Copyright (C) The Qt Company Ltd. and other contributors
- **대응 소스**는 배포자 관리 미러에서 무료로 받을 수 있습니다(LGPLv3가 참조하는 GPLv3 제6조 (d)).
  - [PySide6 · shiboken6](https://github.com/gyqls051-arch/ssakssak-capture/releases/download/sources-qt-6.11.1/pyside-setup-everywhere-src-6.11.1.tar.xz) — SHA-256 `6ffd9835bb0dd2c56f061d62f1616bb1707cfc0202b80e3165d6be087f3965e2`
  - [Qt Base](https://github.com/gyqls051-arch/ssakssak-capture/releases/download/sources-qt-6.11.1/qtbase-everywhere-src-6.11.1.tar.xz) — SHA-256 `d9594a31228aa23ad6b531719a29b45f0f3989fe6c136d45767ea179f233c1ac`
  - [Qt SVG](https://github.com/gyqls051-arch/ssakssak-capture/releases/download/sources-qt-6.11.1/qtsvg-everywhere-src-6.11.1.tar.xz) — SHA-256 `7f3cf02f4824bf03c2c5859ea6db173bf1482a1daf24e6cdf7bc78cfa26a8a94`
  - [Qt Image Formats](https://github.com/gyqls051-arch/ssakssak-capture/releases/download/sources-qt-6.11.1/qtimageformats-everywhere-src-6.11.1.tar.xz) — SHA-256 `b2bf6c6845ac175ed7f819145483ba4676f617aaa6a5012c8efee63c8bbac413`
  - [Qt Translations](https://github.com/gyqls051-arch/ssakssak-capture/releases/download/sources-qt-6.11.1/qttranslations-everywhere-src-6.11.1.tar.xz) — SHA-256 `37c02c81206594c7bb4edca85ac93e8e55a9836b70c960fde6cb0f8623ec5677`
  - [원본 출처와 소스 제공 안내](https://github.com/gyqls051-arch/ssakssak-capture/releases/download/sources-qt-6.11.1/SOURCES-README.md) · [SHA256SUMS.txt](https://github.com/gyqls051-arch/ssakssak-capture/releases/download/sources-qt-6.11.1/SHA256SUMS.txt)
- 소스 다운로드에 문제가 있으면 [배포자에게 사본을 요청할 수 있습니다](https://github.com/gyqls051-arch/ssakssak-capture/issues).
- **출처**: https://www.qt.io/qt-for-python
- **버전**: 6.11.1
- **사용 방식**: PyInstaller가 PySide6 동적 라이브러리(.pyd/.dll)를 번들. 본 앱은 PySide6를 동적으로 import하여 사용 (정적 링크 없음). LGPLv3 의무 사항 준수.
- **사용자 권리**: 본 앱에 번들된 PySide6/Qt 라이브러리를 다른 호환 버전으로 교체할 수 있습니다. 교체 절차는 PyInstaller 빌드 폴더 내 동일 이름의 `.pyd`/`.dll` 파일을 호환 버전으로 덮어쓰기 하시면 됩니다. 이 라이브러리를 고친 것으로 바꿔 쓰거나, 그 수정본을 디버깅하려고 역분석하는 것은 본 앱의 라이선스가 막지 않습니다.
- **Qt 안에 든 제3자 구성요소**: zlib, libpng, libjpeg-turbo, FreeType, HarfBuzz, PCRE2, libtiff, libwebp, double-conversion 등. 저작권 표시와 원문은 `licenses/QT-THIRD-PARTY.txt`
- This software is based in part on the work of the Independent JPEG Group.
- Portions of this software are copyright (c) The FreeType Project (www.freetype.org). All rights reserved.

---

## 3. mss

- **라이선스**: MIT
- **출처**: https://github.com/BoboTiG/python-mss
- **버전**: 10.2.0
- **용도**: 화면 캡처 (스크린샷)

---

## 4. pynput

- **라이선스**: LGPLv3
- **출처**: https://github.com/moses-palmer/pynput
- **버전**: 1.8.2
- **전문**: 동봉된 `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt`
- **용도**: 글로벌 단축키 (Alt+1~9)
- **사용 방식**: 동적 import. 사용자가 호환 버전으로 교체 가능.

---

## 5. Pillow (PIL Fork)

- **라이선스**: MIT-CMU (HPND License)
- **출처**: https://github.com/python-pillow/Pillow
- **버전**: 12.3.0
- **용도**: 이미지 처리

---

## 6. NumPy

- **라이선스**: BSD 3-Clause
- **출처**: https://numpy.org/
- **버전**: 2.4.6
- **용도**: 픽셀 배열 처리

---

## 7. PyInstaller

- **라이선스**: GPLv2+ (with bootloader 예외 조항 — 빌드 결과물은 영향 받지 않음)
- **출처**: https://pyinstaller.org/
- **버전**: 6.21.0
- **포함 방식**: 빌드 도구로만 사용. 사용자에게 배포되는 인스톨러에는 PyInstaller 자체가 포함되지 않으며, 부트로더만 들어갑니다. PyInstaller는 자체 라이선스의 특별 예외로 이 도구로 만든 실행 파일을 원하는 조건으로 배포할 수 있게 허용합니다.

---

## 8. Windows SDK (winsdk)

- **라이선스**: MIT
- **출처**: https://github.com/Microsoft/xlang
- **포함 조건**: `sys_platform == "win32"`
- **용도**: Windows OCR API (Windows.Media.Ocr) 호출

---

## 9. FFmpeg

- **라이선스**: **LGPL-3.0-or-later**. FFmpeg 원본은 LGPL-2.1-or-later이지만 이 빌드는 `--enable-version3`로 만들어져 배포 파일에는 LGPL 3.0 이상이 적용됩니다(`ffmpeg -L` 출력과 같음).
- **전문**: 동봉된 `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` (LGPL 3.0이 GPL 3.0 조항을 참조)
- **버전**은 `n9.1-36-g6a99270c64`입니다. [업스트림 빌드](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-12-15-12-47)의 [고정 ZIP](https://github.com/gyqls051-arch/ssakssak-downloader/releases/download/ffmpeg-mirror-n9.1-20261215/ffmpeg-n9.1-36-g6a99270c64-win64-lgpl-9.1.zip)을 사용합니다.
  - ZIP SHA-256 — `2dadbe8959a1f8cef4db6479f626a0845593c41b3904e94a06bc775ca3d38b2d`
  - `ffmpeg.exe` SHA-256 — `c70380f5d1423eff997a1a3a7e7776624fb2e6d4a169d7acc4652e27bdb3c86e`
- **대응 소스**는 두 파일을 함께 받으세요(LGPLv3가 참조하는 GPLv3 제6조 (d)). [FFmpeg 코어](https://github.com/FFmpeg/FFmpeg/commit/6a99270c64693cc15df80e2fc8ce6b1628a954b5), 고정 빌드 스크립트, 의존성 소스 및 패치를 포함합니다.
  - [소스 1/2](https://github.com/gyqls051-arch/ssakssak-downloader/releases/download/ffmpeg-mirror-n9.1-20261215/ffmpeg-n9.1-36-g6a99270c64-win64-lgpl-sources-1of2.tar) — SHA-256 `dac23b682d8f98bb35e758785c072abf646b528f4c1a0323854c9af65751e9ab`
  - [소스 2/2](https://github.com/gyqls051-arch/ssakssak-downloader/releases/download/ffmpeg-mirror-n9.1-20261215/ffmpeg-n9.1-36-g6a99270c64-win64-lgpl-sources-2of2.tar) — SHA-256 `bc89e086c5a811bf4350863e8bb01c6cbbd6934b7abf1a51b9c2067c15c80e6d`
  - [재빌드 안내](https://github.com/gyqls051-arch/ssakssak-downloader/releases/download/ffmpeg-mirror-n9.1-20261215/README-SOURCES.txt) · [SHA256SUMS.txt](https://github.com/gyqls051-arch/ssakssak-downloader/releases/download/ffmpeg-mirror-n9.1-20261215/SHA256SUMS.txt)
  - 다운로드에 문제가 있으면 [배포자에게 소스 사본을 요청할 수 있습니다](https://github.com/gyqls051-arch/ssakssak-capture/issues).
- **공식 사이트**: https://ffmpeg.org/
- **사용 방식**: `ffmpeg.exe`를 별도 프로세스로 실행합니다. 앱에 링크하지 않습니다.
- **사용자 권리**: 설치 폴더의 `_internal/bin/ffmpeg.exe`를 직접 빌드한 호환 파일로 교체할 수 있습니다.
- **GPL 구성요소**: `libx264`, `libx265`, `libxvid`, `libvidstab`은 꺼져 있습니다(`--disable-*`). 패키징할 때 해시와 구성 옵션을 확인하고 GPL/nonfree 빌드이면 중단합니다.
- **H.264 인코딩**: GPU 인코더(`h264_nvenc`/`h264_qsv`/`h264_amf`), Windows의 `h264_mf`, `libopenh264`(BSD-2-Clause) 순으로 사용합니다.

---

## 10. Inno Setup (인스톨러 컴파일러)

- **라이선스**: Modified BSD-3 (Inno Setup License)
- **출처**: https://jrsoftware.org/isinfo.php
- **포함 방식**: 빌드 도구로만 사용. 인스톨러 산출물에는 Inno Setup 런타임만 들어가며, 이는 자유롭게 재배포 가능.

---

## 11. Pretendard (글꼴)

- **라이선스**: SIL Open Font License 1.1
- **전문**: 동봉된 `_internal/assets/fonts/LICENSE.txt`
- **저작자**: Kil Hyung-jin
- **출처**: https://github.com/orioncactus/pretendard/tree/v1.3.9
- **버전**: 1.3.9 (`PretendardVariable.ttf`, 고치지 않은 원본)
- **사용 방식**: 앱 화면의 글자. 실행 중인 앱에만 등록하며 Windows에 설치하지 않습니다.

---

## 12. OpenSSL (3.0.16, 3.5.9)

- **라이선스**: Apache License 2.0
- **전문**: `licenses/PSF-2.0.txt` 안의 Apache License 2.0
- **소스**: https://github.com/openssl/openssl/releases
- **포함 방식**: `libssl-3*.dll`, `libcrypto-3*.dll` (Python 의 `ssl` 과 Qt 의 TLS 플러그인용)

---

## 13. six (`pynput` 이 쓰는 라이브러리)

- **라이선스**: MIT, Copyright (c) 2010-2024 Benjamin Peterson
- **출처**: https://github.com/benjaminp/six

---

## 14. Microsoft Visual C++ 런타임 / Universal CRT

- **라이선스**: Microsoft Distributable Code (`licenses/PSF-2.0.txt` 의 Windows 추가 조건)
- **포함 방식**: `VCRUNTIME140*.dll`, `MSVCP140*.dll`, `ucrtbase.dll`, `api-ms-win-*.dll` 을 고치지 않고 포함

---

## 15. cryptography 51.0.1 · cffi 2.1.1 · pycparser 3.12 (앱 안 업데이트의 서명 확인)

- **라이선스**: cryptography `Apache-2.0 OR BSD-3-Clause`(전문: `licenses/CRYPTOGRAPHY-APACHE-2.0.txt`, `licenses/CRYPTOGRAPHY-BSD-3.txt`) · cffi `MIT-0`(`licenses/CFFI-LICENSE.txt`) · pycparser `BSD-3-Clause`(`licenses/PYCPARSER-BSD-3.txt`)
- **출처**: https://pypi.org/project/cryptography/ · https://pypi.org/project/cffi/ · https://pypi.org/project/pycparser/
- **용도**: 업데이트 안내에 붙은 게시자의 Ed25519 서명을 확인할 때만 불러옵니다(앱을 켤 때는 불러오지 않습니다). Windows 폴더형 묶음에 들어갑니다.

---

## LGPL 컴포넌트에 대한 사용자 권리

본 앱은 LGPL 컴포넌트(PySide6, pynput, ffmpeg)를 다음 방식으로 사용합니다:

| 컴포넌트 | 사용 방식 | LGPL 의무 충족 |
|---|---|---|
| PySide6 | 동적 import (`.pyd`/`.dll`) | ✅ 사용자가 호환 버전 교체 가능 |
| pynput | 동적 import | ✅ 사용자가 호환 버전 교체 가능 |
| FFmpeg | 별도 프로세스 (subprocess) | ✅ 사용자가 `ffmpeg.exe` 교체 가능 |

---

## 요약 표

| 구성요소 | 라이선스 | 포함/사용 방식 |
|---|---|---|
| cryptography / cffi / pycparser | Apache-2.0 OR BSD-3-Clause / MIT-0 / BSD-3-Clause | 앱 안 업데이트 서명 확인(Windows 폴더형) |

LGPL 3.0과 GPL 3.0 전문은 설치 폴더의 `licenses/`에 동봉합니다. 온라인 전문:
- LGPLv3: https://www.gnu.org/licenses/lgpl-3.0.html

---

## 라이선스 관련 문의

라이선스 의무 위반으로 보이는 부분이 있으면 [Issues](https://github.com/gyqls051-arch/ssakssak-capture/issues/new)로 알려주세요. 즉시 검토하고 수정하겠습니다.
