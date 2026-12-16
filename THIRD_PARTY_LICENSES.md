# Third-Party Licenses

싹싹김치 캡쳐 도구(Ssak Kimchi Capture) 빌드 산출물에는 아래 제3자 소프트웨어가 포함되거나 함께 배포됩니다.
본 앱은 [싹싹김치 프리웨어 라이선스](LICENSE)로 배포하며, 아래 컴포넌트들은 각자의 라이선스 조건에 따릅니다.

---

## 1. Python 런타임 및 표준 라이브러리

- **라이선스**: Python Software Foundation License (PSF-2.0)
- **출처**: https://www.python.org/
- **포함 방식**: PyInstaller가 Python 인터프리터와 표준 라이브러리를 인스톨러에 동적 포함

---

## 2. PySide6 (Qt for Python)

- **라이선스**: LGPL-3.0-only (공급자 표기 `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only` 중 LGPL-3.0 선택). 별도의 Qt 예외 조항은 적용하지 않습니다.
- **전문**: 동봉된 `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt`
- **소스 코드**: https://code.qt.io/cgit/pyside/pyside-setup.git/ , https://download.qt.io/official_releases/QtForPython/
- **출처**: https://www.qt.io/qt-for-python
- **버전**: 6.11.1
- **사용 방식**: PyInstaller가 PySide6 동적 라이브러리(.pyd/.dll)를 번들. 본 앱은 PySide6를 동적으로 import하여 사용 (정적 링크 없음). LGPLv3 의무 사항 준수.
- **사용자 권리**: 본 앱에 번들된 PySide6/Qt 라이브러리를 다른 호환 버전으로 교체할 수 있습니다. 교체 절차는 PyInstaller 빌드 폴더 내 동일 이름의 `.pyd`/`.dll` 파일을 호환 버전으로 덮어쓰기 하시면 됩니다.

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
- **버전**: `n9.1-7-gb19b76de55`
- **배포 파일**: [FFmpeg-Builds `autobuild-2026-11-30-12-45`](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-11-30-12-45)의 `ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-9.1.zip`
  - ZIP SHA-256: `b6542fbb6d391bab3c52f77210e2403b3804b90241c3099f8497d8f4ca772536`
  - `ffmpeg.exe` SHA-256: `4924d3c588793824472614caa2f081bdf59c76bcec7fd9f2943b5a70858f6722`
- **대응 소스**: https://github.com/FFmpeg/FFmpeg/commit/b19b76de55
- **빌드 스크립트**: https://github.com/FFmpeg-Builds/FFmpeg-Builds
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

## LGPL 컴포넌트에 대한 사용자 권리

본 앱은 LGPL 컴포넌트(PySide6, pynput, ffmpeg)를 다음 방식으로 사용합니다:

| 컴포넌트 | 사용 방식 | LGPL 의무 충족 |
|---|---|---|
| PySide6 | 동적 import (`.pyd`/`.dll`) | ✅ 사용자가 호환 버전 교체 가능 |
| pynput | 동적 import | ✅ 사용자가 호환 버전 교체 가능 |
| FFmpeg | 별도 프로세스 (subprocess) | ✅ 사용자가 `ffmpeg.exe` 교체 가능 |

LGPL 3.0과 GPL 3.0 전문은 설치 폴더의 `licenses/`에 동봉합니다. 온라인 전문:
- LGPLv3: https://www.gnu.org/licenses/lgpl-3.0.html

---

## 라이선스 관련 문의

라이선스 의무 위반으로 보이는 부분이 있으면 [Issues](https://github.com/gyqls051-arch/ssakssak-capture/issues/new)로 알려주세요. 즉시 검토하고 수정하겠습니다.
