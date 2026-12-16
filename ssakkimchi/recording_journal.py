"""앱이 만든 녹화 파일의 기록 (~/.ssakkimchi/recordings.json).

이름이 비슷하다는 이유로 파일을 지우거나 옮기지 않는다. 여기 적힌 경로만 앱의 파일로 본다.
녹화를 시작할 때 적고, 결과가 제자리에 놓이면 지운다. 남아 있으면 지난 실행이 도중에 끝난 것이다.
"""
from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .logging_setup import get_logger
from .paths import user_root
from .safe_json import read_json_dict, write_json


log = get_logger("recording_journal")

TEMP_PREFIX = "rec_tmp_"
_ID = re.compile(r"[0-9a-f]{32}")
_lock = threading.Lock()


def _path() -> Path:
    return user_root() / "recordings.json"


@dataclass
class Session:
    """files: 남겨야 할 영상. temps: 언제든 다시 만들 수 있어 지워도 되는 중간 파일."""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    files: list[Path] = field(default_factory=list)
    temps: list[Path] = field(default_factory=list)

    def temp(self, folder: Path, ext: str) -> Path:
        """중간 파일 경로를 정하고 적어 둔다. 이름에 이 녹화의 고유 번호가 든다."""
        path = folder / f"{TEMP_PREFIX}{self.id}.{ext}"
        if path not in self.temps:
            self.temps.append(path)
            save(self)
        return path


def _read() -> dict[str, Session]:
    out: dict[str, Session] = {}
    entries = read_json_dict(_path()).get("sessions")
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not _ID.fullmatch(str(entry.get("id"))):
            continue
        paths = {key: [Path(p) for p in entry.get(key) or [] if isinstance(p, str) and Path(p).is_absolute()]
                 if isinstance(entry.get(key), list) else [] for key in ("files", "temps")}
        # 기록이 손상됐더라도 고유 번호가 없는 파일은 지울 대상이 되지 않는다.
        temps = [p for p in paths["temps"] if p.name.startswith(TEMP_PREFIX + entry["id"])]
        out[entry["id"]] = Session(entry["id"], paths["files"], temps)
    return out


def _change(change) -> None:
    with _lock:
        try:
            sessions = _read()
            change(sessions)
            write_json(_path(), {"sessions": [
                {"id": s.id, "files": [str(p) for p in s.files], "temps": [str(p) for p in s.temps]}
                for s in sessions.values()]})
        except OSError:
            # 적지 못하면 다음 실행 때 정리·복구하지 못할 뿐, 파일은 그대로 남는다.
            log.exception("writing the recording journal failed")


def load() -> list[Session]:
    with _lock:
        return list(_read().values())


def save(session: Session) -> None:
    _change(lambda sessions: sessions.__setitem__(session.id, session))


def drop(session: Session) -> None:
    _change(lambda sessions: sessions.pop(session.id, None))
