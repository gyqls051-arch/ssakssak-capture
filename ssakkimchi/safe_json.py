"""설정 JSON 읽기·쓰기 공용 함수.

- 쓰기: 같은 폴더의 임시 파일에 다 쓴 뒤 교체한다. 도중에 꺼져도 이전 파일이 남는다.
- 읽기: 손상된 파일은 ``<이름>.bad`` 로 한 벌 남기고 빈 값으로 시작한다.
  다른 프로그램이 잡고 있어 읽지 못한 파일도 덮어쓰기 전에 같은 이름으로 남긴다.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from .logging_setup import get_logger


log = get_logger("safe_json")

_unread: set[Path] = set()  # 있지만 읽지 못한 파일. 덮어쓰기 전에 한 벌 남긴다


def _read_bytes(path: Path) -> bytes:
    # 백신·동기화 프로그램이 잠깐 잡고 있으면 빈 설정으로 시작하지 않게 다시 읽는다.
    for attempt in range(3):
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise
        except OSError:
            if attempt == 2:
                raise
            time.sleep(0.05)
    raise AssertionError("unreachable")


def _load_json_dict(path: Path) -> dict | None:
    """JSON 객체를 읽는다. 없거나 읽을 수 없거나 손상됐으면 None."""
    try:
        raw = _read_bytes(path)
    except OSError as exc:
        if not isinstance(exc, FileNotFoundError):
            log.warning("settings file unreadable: %s (%s)", path.name, exc)
            _unread.add(path)
        return None
    _unread.discard(path)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        if isinstance(data, dict):
            return data
    except (ValueError, RecursionError):
        pass
    log.warning("settings file corrupted, using defaults: %s", path.name)
    try:
        path.with_name(path.name + ".bad").write_bytes(raw)
    except OSError:
        pass
    return None


def read_json_dict(path: Path) -> dict:
    """JSON 객체를 읽는다. 없거나 읽을 수 없거나 손상됐으면 빈 dict."""
    return _load_json_dict(path) or {}


def read_json_dict_or_none(path: Path) -> dict | None:
    """JSON 객체를 읽는다. 없거나 읽을 수 없거나 손상됐으면 None."""
    return _load_json_dict(path)


def write_json(path: Path, data: dict) -> None:
    """원자적 저장. 실패하면 OSError를 던지고 기존 파일은 그대로 둔다."""
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def write_text(path: Path, payload: str) -> None:
    """원자적 저장. 실패하면 OSError를 던지고 기존 파일은 그대로 둔다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # tempfile은 쓰기가 막힌 폴더에서 이름을 바꿔 가며 끝없이 다시 시도한다(Windows).
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with tmp.open("x", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        if path in _unread:
            if path.exists():
                path.with_name(path.name + ".bad").write_bytes(path.read_bytes())
            _unread.discard(path)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
