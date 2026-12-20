import ctypes
import os
from pathlib import Path
from typing import Optional

from .tokens import APP_NAME


def user_root() -> Path:
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".ssakkimchi"


def legacy_captures_dir() -> Path:
    return user_root() / "captures"


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(data1: int, data2: int, data3: int, tail: str) -> _GUID:
    return _GUID(data1, data2, data3, (ctypes.c_ubyte * 8)(*bytes.fromhex(tail)))


_FOLDERID_PICTURES = _guid(0x33E28130, 0x4E1E, 0x4676, "835A98395C3BC3BB")
_FOLDERID_DESKTOP = _guid(0xB4BFCC3A, 0xDB2C, 0x424C, "B0297FE99A87C641")
_FOLDERID_DOCUMENTS = _guid(0xFDD39AD0, 0x238F, 0x46AF, "ADB46C85480369C7")
_FOLDERID_DOWNLOADS = _guid(0x374DE290, 0x123F, 0x4565, "916439C4925E467B")


def _known_folder(folder_id: _GUID) -> Optional[Path]:
    """Windows가 알려 주는 실제 폴더. OneDrive로 옮겼으면 그 위치를 돌려준다."""
    if not hasattr(ctypes, "WinDLL"):
        return None
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        ole32 = ctypes.WinDLL("ole32")
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoTaskMemFree.restype = None
        path_ptr = ctypes.c_void_p()
        hr = shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path_ptr))
        if hr != 0 or not path_ptr.value:
            return None
        try:
            value = ctypes.wstring_at(path_ptr.value)
        finally:
            ole32.CoTaskMemFree(path_ptr)
        return Path(value) if value else None
    except (OSError, AttributeError, ValueError, TypeError, ctypes.ArgumentError):
        return None


def pictures_dir() -> Optional[Path]:
    return _known_folder(_FOLDERID_PICTURES)


def _display_roots():
    return [
        (pictures_dir(), "사진"),
        (_known_folder(_FOLDERID_DESKTOP), "바탕 화면"),
        (_known_folder(_FOLDERID_DOCUMENTS), "문서"),
        (_known_folder(_FOLDERID_DOWNLOADS), "다운로드"),
    ]


def display_folder(path: Path) -> str:
    """설정·안내에 보여 줄 읽기 쉬운 폴더 이름. 사진 폴더 아래면 '사진 > 싹싹캡처'."""
    try:
        target = Path(path).expanduser().resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return str(path)
    for root, name in _display_roots():
        if root is None:
            continue
        try:
            rel = target.relative_to(root.expanduser().resolve(strict=False))
        except (ValueError, OSError, RuntimeError):
            continue
        if not rel.parts:
            return name
        return " > ".join((name, *rel.parts))
    parts = target.parts
    return " > ".join(parts[-2:]) if len(parts) >= 2 else (target.name or str(target))


def palette_path() -> Path:
    return user_root() / "palette.json"


def settings_path() -> Path:
    return user_root() / "settings.json"


def update_prefs_path() -> Path:
    return user_root() / "update_prefs.json"


_FORBIDDEN_PREFIXES = (
    "\\\\.\\",
    "\\\\?\\",
    "//./",
    "//?/",
)


def resolved_safe_path(candidate: Path) -> Optional[Path]:
    """사용자 폴더로 쓸 수 있는 절대 경로면 한 번만 풀어서 돌려준다. 아니면 None."""
    raw = str(candidate)
    if any(raw.startswith(prefix) for prefix in _FORBIDDEN_PREFIXES):
        return None
    try:
        resolved = candidate.expanduser().resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return None
    s = str(resolved)
    if any(s.startswith(prefix) for prefix in _FORBIDDEN_PREFIXES):
        return None
    forbidden_roots = []
    win_root = os.environ.get("SystemRoot")
    if win_root:
        forbidden_roots.append(Path(win_root).resolve())
    program_files = os.environ.get("ProgramFiles")
    if program_files:
        forbidden_roots.append(Path(program_files).resolve())
    program_files_x86 = os.environ.get("ProgramFiles(x86)")
    if program_files_x86:
        forbidden_roots.append(Path(program_files_x86).resolve())
    for forbidden in forbidden_roots:
        try:
            resolved.relative_to(forbidden)
            return None
        except ValueError:
            continue
    return resolved


def is_safe_user_path(candidate: Path) -> bool:
    return resolved_safe_path(candidate) is not None


def pictures_captures_dir() -> Optional[Path]:
    """새 사용자의 기본 저장 폴더 후보: Windows 사진 폴더 아래 '싹싹캡처'."""
    pictures = pictures_dir()
    if pictures is None:
        return None
    try:
        if pictures.exists() and not pictures.is_dir():
            return None
    except OSError:
        return None
    return resolved_safe_path(pictures / APP_NAME)


def has_existing_user_data() -> bool:
    """이미 이 앱을 쓰던 사용자인지. 설정·팔레트 파일이나 예전 기본 폴더가 있으면 그렇다."""
    try:
        return (settings_path().exists() or palette_path().exists()
                or legacy_captures_dir().exists())
    except OSError:
        return True


def default_captures_dir() -> Path:
    """저장 폴더를 정하지 않았을 때 쓰는 폴더. 새 사용자는 사진 > 싹싹캡처, 쓰던 사용자는 지금 폴더."""
    if not has_existing_user_data():
        candidate = pictures_captures_dir()
        if candidate is not None:
            return candidate
    return legacy_captures_dir()
