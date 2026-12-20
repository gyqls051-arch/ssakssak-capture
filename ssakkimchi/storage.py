"""palette.json: 추출한 색, 단축키, 도크 상태."""
import re
from pathlib import Path
from typing import Any, Dict, Optional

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
            "guide_seen": False,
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


def prtsc_record(value: Optional[int]) -> Dict[str, Any]:
    """바꾸기 전의 Windows PrtSc 값. None은 '값이 없었음'이라 따로 표시해 손상과 구별한다."""
    return {"value": value, "existed": value is not None}


def _read_prtsc_record(saved: object) -> Dict[str, Any]:
    """확실히 알 수 있는 기록만 그대로, 나머지는 {"unknown": True}."""
    if isinstance(saved, dict):
        value, existed = saved.get("value"), saved.get("existed")
        if value is None and existed is False:
            return prtsc_record(None)
        if type(value) is int and 0 <= value <= 0xFFFFFFFF and existed is not False:
            return prtsc_record(value)
    return {"unknown": True}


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
        if "prtsc_original" in settings_in:
            merged["settings"]["prtsc_original"] = _read_prtsc_record(settings_in["prtsc_original"])
        if settings_in.get("guide_seen") is True:
            merged["settings"]["guide_seen"] = True
    return merged


def save_data(data: Dict[str, Any]) -> None:
    write_json(_storage_path(), data)
