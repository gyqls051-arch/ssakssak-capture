"""싹싹캡처 — 배포용 패키징 한 방 스크립트.

1) bin/ffmpeg.exe 확보 (고정된 LGPL 빌드만 허용, SHA-256·라이선스가 다르면 중단)
2) pyinstaller build.spec 실행
3) dist/싹싹김치 캡처/ 폴더에 README.txt와 라이선스 문서 넣기
4) dist/싹싹김치 캡처.zip 으로 압축

실행: 프로젝트 루트에서 `python tools/package.py`  또는 `package.bat` 더블클릭.
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_versions
from ffmpeg_guard import ensure_ffmpeg, verify_ffmpeg
from make_keep_list import make_keep_list, make_package_manifest


ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT / "bin"
FFMPEG_PATH = BIN_DIR / "ffmpeg.exe"
DIST_ROOT = ROOT / "dist"
APP_FOLDER_NAME = "싹싹김치 캡처"
APP_FOLDER = DIST_ROOT / APP_FOLDER_NAME
BUNDLED_FFMPEG = APP_FOLDER / "_internal" / "bin" / "ffmpeg.exe"
README_PATH = APP_FOLDER / "README.txt"
ZIP_PATH = DIST_ROOT / f"{APP_FOLDER_NAME}.zip"
ISS_PATH = ROOT / "installer.iss"

_ISCC_CANDIDATES = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path("C:/Program Files (x86)/Inno Setup 6/ISCC.exe"),
    Path("C:/Program Files/Inno Setup 6/ISCC.exe"),
]

# 앱은 싹싹김치 프리웨어 라이선스로 배포한다(LICENSE). GPL 구성요소를 번들하지 않도록
# ffmpeg는 tools/ffmpeg-manifest.json에 고정한 LGPL-3.0 빌드만 쓴다. 검사는 ffmpeg_guard.py.
LICENSE_FILES = ("LICENSE", "THIRD_PARTY_LICENSES.md", "licenses")


README_TEMPLATE = """싹싹캡처 - 사용 안내
====================

[설치 / 실행]
1. 압축을 원하는 위치에 풀어주세요 (예: C:\\Program Files\\싹싹김치 캡처\\).
2. 폴더 안의 "싹싹김치 캡처.exe"를 더블클릭하세요.
3. 처음 실행 시 Windows Defender SmartScreen 경고가 뜰 수 있어요.
   "추가 정보" → "실행" 을 누르면 됩니다 (코드 서명이 안 된 일반 앱은 누구나 이 단계가 있어요).

[사용법]
- 화면 가장자리에 도크가 떠요. 아이콘 클릭으로 캡처. 처음 켤 때 사용 안내가 한 번 뜹니다.
- 캡처한 그림은 클립보드에 복사되고 저장 폴더에 PNG로 저장됩니다. 미리보기의 [저장 폴더 열기]로 위치를 볼 수 있어요.
- 부분 캡처는 마우스가 있는 모니터 한 화면 안에서 드래그합니다. Esc 또는 우클릭으로 취소합니다.
- 도크 우클릭 → 설정 / 단축키 설정 / 저장 경로 변경 / 정보 / 종료.
- 도크를 닫아도 트레이 아이콘에 남습니다. 완전히 끄려면 도크 끝의 X, 도크 우클릭 → "싹싹캡처 종료", 또는 트레이 우클릭 → "싹싹캡처 종료".
- 도크의 카메라 아이콘이나 빈 곳을 끌면 옮길 수 있어요.

[기본 단축키] (왼손 한 손으로 OK)
  Alt+1  부분 캡처
  Alt+2  전체 캡처
  Alt+3  창 캡처
  Alt+4  스크롤 캡처
  Alt+5  색 추출
  Alt+6  거리 측정
  Alt+7  OCR
  Alt+8  화면 녹화 (시작/정지)
  Alt+9  GIF 녹화 (시작/정지)

[캡처 저장 위치]
- 새로 설치한 경우: 사진 폴더 아래 "싹싹캡처" (OneDrive로 옮겼으면 그 위치)
- 예전 버전을 쓰던 경우: 지금 쓰던 폴더를 그대로 씁니다 (기본 C:\\Users\\<사용자>\\.ssakkimchi\\captures\\)
- 도크 우클릭 → "캡처 저장 경로 변경..." 에서 변경 가능.

[트러블슈팅]
- 도크가 안 보임: 트레이 아이콘(우측 하단) 더블클릭, 또는 다시 exe 실행.
- 단축키가 안 먹음: 다른 앱(게임/캡처도구/마우스 유틸)과 충돌일 수 있어요.
   도크 우클릭 → 단축키 설정 → [테스트] 버튼으로 확인 후 다른 키로 변경.
- 부분캡처가 안 됨: 마우스가 있는 모니터 한 화면만 덮어요 (모니터 경계 가로지르는 캡처 불가).
- 녹화가 비정상 종료됨: ffmpeg 문제. 도크 우클릭 → "정보 / 진단..." 에서 정보 확인.
- 진단 정보가 필요해요: 도크 우클릭 → "정보 / 진단..." → [진단 정보 복사] 또는 [로그 폴더 열기]
   로그 위치: C:\\Users\\<사용자>\\.ssakkimchi\\logs\\ssakkimchi.log

[제거]
- 폴더 통째로 삭제. 사용자 데이터는 C:\\Users\\<사용자>\\.ssakkimchi\\ 폴더 (수동 삭제).
- PrtSc 가로채기 기능을 켰었다면 도크 우클릭에서 먼저 "Windows 기본으로 되돌리기"를 누르세요.

문제 생기면 도크 우클릭 → "싹싹캡처 종료" 후 다시 실행해보세요.
"""


def _configure_stdio() -> None:
    """Windows 영문 로케일(cp1252)에서도 한글/기호 로그가 깨지지 않게 UTF-8로 고정."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                pass


_configure_stdio()


def log(msg: str) -> None:
    print(f"[package] {msg}")


# 배포할 수 없거나(Qt Virtual Keyboard 는 GPL 전용) 쓰지 않는 Qt 부품. build.spec 의 _DROP 이 뺀다.
BANNED_PARTS = re.compile(r"virtualkeyboard|qt6qml|qt6quick|qt6pdf|^qpdf|opengl32sw", re.I)
# 앱 안 업데이트의 서명 확인에 필요한 부품. 빠지면 업데이트 확인이 조용히 실패하므로 빌드에서 막는다.
SIGNATURE_PARTS = {
    "cryptography(서명 확인)": re.compile(r"(^|/)cryptography/hazmat/bindings/_rust.*\.pyd$"),
    "_cffi_backend": re.compile(r"(^|/)_cffi_backend.*\.pyd$"),
}


def check_bundle(folder: Path = APP_FOLDER) -> None:
    names = [p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()]
    found = sorted(p.name for p in folder.rglob("*") if p.is_file() and BANNED_PARTS.search(p.name))
    if found:
        raise RuntimeError(f"빼야 할 Qt 부품이 빌드에 들어갔음: {', '.join(found)}")
    missing = [label for label, pattern in SIGNATURE_PARTS.items()
               if not any(pattern.search(name) for name in names)]
    if missing:
        raise RuntimeError(f"서명 확인 부품이 빌드에 없음: {', '.join(missing)}")


def run_pyinstaller() -> None:
    log("running pyinstaller...")
    cmd = [sys.executable, "-m", "PyInstaller", "build.spec", "--noconfirm", "--clean"]
    creation = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(
        cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", env=env, creationflags=creation,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        raise RuntimeError(f"pyinstaller failed (rc={proc.returncode})")
    # 실제로 배포되는 사본을 한 번 더 확인한다.
    verify_ffmpeg(BUNDLED_FFMPEG)
    check_bundle()
    log(f"wrote {make_keep_list(APP_FOLDER).name}")
    log("pyinstaller done")


def write_readme() -> None:
    if not APP_FOLDER.is_dir():
        raise RuntimeError(f"build folder missing: {APP_FOLDER}")
    README_PATH.write_text(README_TEMPLATE, encoding="utf-8")
    for name in LICENSE_FILES:
        source, target = ROOT / name, APP_FOLDER / name
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
        else:
            shutil.copy2(source, target)
    log(f"wrote {README_PATH.name} + 라이선스 문서")


def _find_iscc() -> Optional[Path]:
    for c in _ISCC_CANDIDATES:
        if c.is_file():
            return c
    on_path = shutil.which("iscc")
    if on_path:
        return Path(on_path)
    return None


def build_installer() -> Optional[Path]:
    """Inno Setup으로 단일 파일 인스톨러 빌드. 없으면 안내만 하고 skip."""
    verify_ffmpeg(BUNDLED_FFMPEG)
    make_package_manifest(APP_FOLDER)
    iscc = _find_iscc()
    if iscc is None:
        log("Inno Setup 없음 — 인스톨러 skip.")
        log("  설치: winget install JRSoftware.InnoSetup  (5MB, ~30초)")
        log("  또는: https://jrsoftware.org/isdl.php")
        return None
    log(f"compiling installer with {iscc.name}...")
    creation = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    proc = subprocess.run(
        [str(iscc), "/Q", str(ISS_PATH)],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", creationflags=creation,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        log(f"ISCC failed (rc={proc.returncode}) — 인스톨러 skip.")
        return None
    sys.path.insert(0, str(ROOT))
    from ssakkimchi.version import VERSION
    expected = DIST_ROOT / f"Setup_SsakKimchiCapture_{VERSION}.exe"
    setup = expected if expected.is_file() else None
    if setup is None:
        log("Setup_*.exe 못 찾음.")
        return None
    size_mb = setup.stat().st_size / 1024 / 1024
    log(f"installer ready: {setup} ({size_mb:.1f} MB)")
    return setup


def zip_bundle() -> None:
    # --bundle-only도 이 길을 지난다. 배포되는 사본이 다르면 ZIP을 만들지 않는다.
    verify_ffmpeg(BUNDLED_FFMPEG)
    log(f"wrote {make_package_manifest(APP_FOLDER).name}")
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    log(f"zipping → {ZIP_PATH.name} (이거 좀 걸려요)...")
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, _, files in os.walk(APP_FOLDER):
            for f in files:
                full = Path(root) / f
                arc = Path(APP_FOLDER_NAME) / full.relative_to(APP_FOLDER)
                zf.write(full, str(arc))
    size_mb = ZIP_PATH.stat().st_size / 1024 / 1024
    log(f"zip ready: {ZIP_PATH} ({size_mb:.1f} MB)")


def _system_powershell() -> str:
    buf = ctypes.create_unicode_buffer(32768)
    count = ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf))
    if count <= 0 or count >= len(buf):
        raise RuntimeError("Windows 시스템 경로를 확인하지 못했습니다")
    return str(Path(buf.value) / "WindowsPowerShell" / "v1.0" / "powershell.exe")


def sign_artifact(artifact: Path) -> None:
    sys.path.insert(0, str(ROOT))
    from ssakkimchi.tokens import APP_PRODUCT_NAME
    from ssakkimchi.version import VERSION
    subprocess.run([_system_powershell(), "-NoProfile", "-NonInteractive", "-File",
                    str(ROOT / "tools" / "sign_release.ps1"), "-Artifact",
                    str(artifact.relative_to(ROOT)), "-Product", APP_PRODUCT_NAME,
                    "-Version", VERSION], cwd=str(ROOT), check=True)


def main() -> int:
    _configure_stdio()
    try:
        wrong = check_versions.problems()
        if wrong:
            raise RuntimeError("버전이 서로 다름 (docs/release.md)\n  " + "\n  ".join(wrong))
        if "--prepare-only" in sys.argv:
            ensure_ffmpeg(FFMPEG_PATH, log)
            run_pyinstaller()
            write_readme()
            return 0
        if "--bundle-only" in sys.argv:
            zip_bundle()
            if build_installer() is None:
                raise RuntimeError("Release installer is required")
            return 0
        ensure_ffmpeg(FFMPEG_PATH, log)
        run_pyinstaller()
        if os.environ.get("SSAK_RELEASE_BUILD") == "1":
            sign_artifact(APP_FOLDER / "싹싹김치 캡처.exe")
        write_readme()
        zip_bundle()
        installer = build_installer()
        if os.environ.get("SSAK_RELEASE_BUILD") == "1":
            if installer is None:
                raise RuntimeError("Signed release requires the installer")
            sign_artifact(installer)
    except Exception as exc:
        log(f"FAILED: {exc}")
        return 1
    log("=== 배포 패키지 준비 끝 ===")
    if installer is not None:
        log(f"  → 인스톨러(추천, 더블클릭 한 번 설치): {installer}")
    log(f"  → ZIP(수동 압축 풀기 방식): {ZIP_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
