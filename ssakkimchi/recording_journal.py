"""앱이 만든 녹화 파일의 기록 (~/.ssakkimchi/recordings.json).

이름이 비슷하다는 이유로 파일을 지우거나 옮기지 않는다. 여기 적혀 있고, 이름에 그 녹화의
고유 번호까지 든 경로만 앱의 작업 파일로 본다. 기록이 손상돼 사용자 파일이 적혀 있어도 손대지 않는다.
녹화를 시작할 때 적고, 결과가 제자리에 놓이면 지운다. 남아 있으면 지난 실행이 도중에 끝난 것이다.
"""
from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .logging_setup import get_logger
from .paths import user_root
from .safe_json import read_json_dict, write_json


log = get_logger("recording_journal")

# 1.0.7 이하는 켜질 때 저장 폴더의 *rec_tmp_*.mp4 와 *.palette.png 를 지운다.
# 함께 켜져도 우리 작업 파일이 걸리지 않게 그 두 모양을 쓰지 않는다 (2026-12-16).
TEMP_PREFIX = "ssakrec_"
_ID = re.compile(r"[0-9a-f]{32}")
# 기록에 적혀 있어도 이 종류만 지운다. 원본(.mp4)은 어디에 적혀 있든 원본으로 본다.
_DISPOSABLE = ("gif", "colors.png", "part", "repack.mp4")
_SOURCE = re.compile(TEMP_PREFIX + r"[0-9a-f]{32}\.mp4")
_lock = threading.Lock()


def _path() -> Path:
    return user_root() / "recordings.json"


@dataclass
class Session:
    """files: 남겨야 할 영상. temps: 다시 만들 수 있는 중간 파일.

    moved: 작업 파일 → (옮기기로 한 최종 위치, 그 이름으로 바뀔 파일, 그 내용의 sha256).
    이름을 바꾸기 직전에 적는다. 도중에 꺼지면 다음 실행이 내용을 비교해 이미 옮긴 것을 알아본다.
    원본의 이름만 바꾸는 것이면 지울 것이 없으므로 sha256은 빈 문자열이다."""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    files: list[Path] = field(default_factory=list)
    temps: list[Path] = field(default_factory=list)
    moved: dict[Path, tuple[Path, Path, str]] = field(default_factory=dict)
    started: datetime = field(default_factory=datetime.now)

    def path(self, folder: Path, ext: str) -> Path:
        """이 녹화의 고유 번호가 든 작업 파일 이름."""
        return folder / f"{TEMP_PREFIX}{self.id}.{ext}"

    def owns(self, path: Path) -> bool:
        return path.name.startswith(f"{TEMP_PREFIX}{self.id}.")

    def is_disposable(self, path: Path) -> bool:
        return any(path == self.path(path.parent, ext) for ext in _DISPOSABLE)

    def temp(self, folder: Path, ext: str) -> Path:
        """중간 파일 경로를 정하고 적어 둔다."""
        path = self.path(folder, ext)
        if path not in self.temps:
            self.temps.append(path)
            save(self)
        return path


def _as_path(value) -> Path | None:
    if not isinstance(value, str) or "\0" in value:
        return None
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return None
    path = Path(value)
    return path if path.is_absolute() else None


def _read() -> dict[str, Session]:
    """모양이 이상한 부분은 건너뛴다. 어떤 내용이 들어 있어도 예외를 내지 않는다."""
    out: dict[str, Session] = {}
    entries = read_json_dict(_path()).get("sessions")
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        if not isinstance(entry.get("id"), str) or not _ID.fullmatch(entry["id"]):
            continue
        session = Session(entry["id"])
        for key in ("files", "temps"):
            values = entry.get(key)
            for path in map(_as_path, values if isinstance(values, list) else []):
                if path is None:
                    continue
                if path == session.path(path.parent, "mp4") or (key == "files" and path.suffix == ".gif"):
                    if session.owns(path) and path not in session.files:
                        session.files.append(path)
                elif session.is_disposable(path) and path not in session.temps:
                    session.temps.append(path)
        moved = entry.get("moved")
        for src, value in moved.items() if isinstance(moved, dict) else []:
            if not isinstance(value, list) or len(value) != 3 or not isinstance(value[2], str):
                continue
            src, dst, via = (_as_path(p) for p in (src, *value[:2]))
            if None not in (src, dst, via) and session.owns(src) and session.owns(via):
                session.moved[src] = (dst, via, value[2])
        out[session.id] = session
    return out


def _change(change) -> None:
    with _lock:
        try:
            sessions = _read()
            change(sessions)
            write_json(_path(), {"sessions": [
                {"id": s.id, "files": [str(p) for p in s.files], "temps": [str(p) for p in s.temps],
                 "moved": {str(src): [str(dst), str(via), digest]
                           for src, (dst, via, digest) in s.moved.items()}}
                for s in sessions.values()]})
        except (OSError, ValueError):
            # 적지 못해도 파일은 그대로 남는다. 다음 실행 때 unrecorded()가 찾아 위치를 알린다.
            log.exception("writing the recording journal failed")


def load() -> list[Session]:
    with _lock:
        return list(_read().values())


def save(session: Session) -> None:
    _change(lambda sessions: sessions.__setitem__(session.id, session))


def drop(session: Session) -> None:
    _change(lambda sessions: sessions.pop(session.id, None))


def unrecorded(sessions: list[Session], folders: list[Path]) -> list[Path]:
    """기록이 손상됐거나 적지 못해 기록에 없는 원본 영상. 위치를 알리는 데만 쓴다."""
    known = {path for session in sessions for path in session.files}
    found: list[Path] = []
    for folder in folders:
        try:
            found += [p for p in sorted(folder.iterdir())
                      if _SOURCE.fullmatch(p.name) and p not in known and p.stat().st_size]
        except OSError:
            continue
    return found
