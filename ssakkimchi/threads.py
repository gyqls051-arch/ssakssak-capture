"""끝나지 않은 QThread를 안전하게 놓기.

실행 중인 QThread 객체가 사라지면 Qt가 앱을 통째로 끝낸다. 제때 끝나지 않으면 여기서 붙잡아 둔다."""
from __future__ import annotations

from PySide6.QtCore import QThread


_unfinished: set[QThread] = set()


def release(thread: QThread | None, timeout_ms: int = 3000) -> bool:
    """끝나기를 잠깐 기다린다. 그래도 돌고 있으면 붙잡아 두고 False."""
    for old in [t for t in _unfinished if t.isFinished()]:
        _unfinished.discard(old)
    if thread is None or thread.wait(timeout_ms):
        return True
    _unfinished.add(thread)
    return False


def any_unfinished() -> bool:
    return any(t.isRunning() for t in _unfinished)
