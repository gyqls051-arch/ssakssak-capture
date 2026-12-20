import os
from pathlib import Path
from typing import Optional


def user_root() -> Path:
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".ssakkimchi"


def default_captures_dir() -> Path:
    return user_root() / "captures"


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
