"""settings.json: 캡처 저장 폴더."""
from pathlib import Path
from typing import Optional

from .paths import default_captures_dir, is_safe_user_path, settings_path
from .safe_json import read_json_dict, write_json


def _requested_captures_dir() -> Path:
    """사용자가 고른 폴더. 고르지 않았거나 허용되지 않는 경로면 기본 폴더."""
    raw = read_json_dict(settings_path()).get("captures_dir")
    if isinstance(raw, str) and raw:
        try:
            p = Path(raw).expanduser()
            # 상대 경로는 실행 위치에 따라 다른 곳에 저장되므로 받지 않는다.
            if p.is_absolute() and is_safe_user_path(p):
                return p.resolve(strict=False)
        except (OSError, RuntimeError, ValueError):
            pass
    return default_captures_dir()


def get_captures_dir() -> Path:
    """실제로 저장할 폴더. 고른 폴더를 만들 수 없으면(USB 분리 등) 기본 폴더."""
    p = _requested_captures_dir()
    try:
        p.mkdir(parents=True, exist_ok=True)
        return p
    except (OSError, ValueError):
        p = default_captures_dir()
        p.mkdir(parents=True, exist_ok=True)
        return p


def saved_elsewhere(path: Path) -> bool:
    """고른 폴더가 아닌 곳에 저장됐는지."""
    return Path(path).parent != _requested_captures_dir()


def set_captures_dir(path: Optional[Path]) -> bool:
    data = read_json_dict(settings_path())
    if path is None:
        data.pop("captures_dir", None)
    else:
        p = Path(path).expanduser()
        if not p.is_absolute() or not is_safe_user_path(p):
            return False
        data["captures_dir"] = str(p.resolve(strict=False))
    write_json(settings_path(), data)
    return True
