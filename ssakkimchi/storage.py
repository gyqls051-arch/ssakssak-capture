"""palette.json: 추출한 색, 단축키, 도크 상태."""
import re
from pathlib import Path
from typing import Any, Dict

from .actions import default_hotkeys
from .hotkeys import normalize_combo
from .paths import palette_path, user_root
from .safe_json import read_json_dict, write_json


_HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
_DOCK_EDGES = ("left", "right", "top", "bottom")


def _storage_path() -> Path:
    user_root().mkdir(parents=True, exist_ok=True)
    return palette_path()


def default_data() -> Dict[str, Any]:
    return {
        "palette": [],
        "settings": {
            "hotkeys": default_hotkeys(),
        },
    }


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def clean_dock_state(value: object) -> Dict[str, Any]:
    """저장된 도크 상태에서 쓸 수 있는 값만 남긴다. 쓸 수 없으면 빈 dict."""
    if not isinstance(value, dict) or value.get("edge") not in _DOCK_EDGES:
        return {}
    out: Dict[str, Any] = {"edge": value["edge"], "tucked": value.get("tucked") is True}
    offset = value.get("offset")
    out["offset"] = float(offset) if _is_number(offset) and 0.0 <= offset <= 1.0 else 0.5
    screen = value.get("screen")
    if isinstance(screen, dict):
        out["screen"] = {
            "name": str(screen.get("name") or "")[:200],
            "x": int(screen["x"]) if isinstance(screen.get("x"), int) else 0,
            "y": int(screen["y"]) if isinstance(screen.get("y"), int) else 0,
        }
    return out


def load_data() -> Dict[str, Any]:
    data = read_json_dict(_storage_path())
    merged = default_data()
    if isinstance(data.get("palette"), list):
        merged["palette"] = [
            c for c in data["palette"] if isinstance(c, str) and _HEX_COLOR.fullmatch(c)
        ]
    settings_in = data.get("settings")
    if isinstance(settings_in, dict):
        if isinstance(settings_in.get("hotkeys"), dict):
            merged["settings"]["hotkeys"].update(
                {k: normalize_combo(v) for k, v in settings_in["hotkeys"].items()
                 if isinstance(v, str)}
            )
        dock = clean_dock_state(settings_in.get("dock"))
        if dock:
            merged["settings"]["dock"] = dock
        original = settings_in.get("prtsc_original")
        if isinstance(original, dict):
            value = original.get("value")
            merged["settings"]["prtsc_original"] = {"value": value if value in (0, 1) else None}
    return merged


def save_data(data: Dict[str, Any]) -> None:
    write_json(_storage_path(), data)
