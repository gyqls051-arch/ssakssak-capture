"""settings.json: 캡처 저장 폴더."""
from pathlib import Path
from typing import Optional

from .paths import default_captures_dir, resolved_safe_path, settings_path
from .safe_json import read_json_dict, write_json


def _raw_captures_dir() -> Optional[str]:
    raw = read_json_dict(settings_path()).get("captures_dir")
    return raw if isinstance(raw, str) and raw else None


def _migrate_captures_dir(resolved: Path) -> None:
    data = read_json_dict(settings_path())
    if data.get("captures_dir") == str(resolved):
        return
    data["captures_dir"] = str(resolved)
    try:
        write_json(settings_path(), data)
    except OSError:
        pass  # 다음 실행에 다시 시도한다


def _stored_captures_dir() -> Optional[Path]:
    """설정에 적어 둔 저장 폴더. 1.0.9 이하가 상대 경로로 적어 둔 값은 그때처럼
    실행 위치 기준으로 풀어 같은 곳을 이어 쓰고, 다음 실행부터 실행 위치가 바뀌어도
    유지되게 절대 경로로 이관한다. 쓸 수 없는 경로면 None."""
    raw = _raw_captures_dir()
    if raw is None:
        return None
    try:
        chosen = Path(raw).expanduser()
        relative = not chosen.is_absolute()
        if relative:
            chosen = Path.cwd() / chosen
        resolved = resolved_safe_path(chosen)
    except (OSError, RuntimeError, ValueError):
        return None
    if resolved is None:
        return None
    if relative:
        _migrate_captures_dir(resolved)
    return resolved


def get_captures_dir() -> Path:
    """실제로 저장할 폴더. 고른 폴더를 만들 수 없으면(USB 분리 등) 기본 폴더."""
    p = _stored_captures_dir() or default_captures_dir()
    try:
        p.mkdir(parents=True, exist_ok=True)
        return p
    except (OSError, ValueError):
        p = default_captures_dir()
        p.mkdir(parents=True, exist_ok=True)
        return p


def saved_elsewhere(path: Path) -> bool:
    """고른 폴더가 아닌 곳에 저장됐는지. 고른 폴더를 쓸 수 없으면 기본 폴더여도 True."""
    parent = Path(path).parent
    stored = _stored_captures_dir()
    if stored is None:
        if _raw_captures_dir() is not None:
            return True  # 설정은 있지만 쓸 수 없어 기본 폴더에 저장했다
        return parent != default_captures_dir()
    return parent != stored


def set_captures_dir(path: Optional[Path]) -> bool:
    data = read_json_dict(settings_path())
    if path is None:
        data.pop("captures_dir", None)
    else:
        p = Path(path).expanduser()
        if not p.is_absolute():
            return False
        resolved = resolved_safe_path(p)
        if resolved is None:
            return False
        data["captures_dir"] = str(resolved)
    write_json(settings_path(), data)
    return True
