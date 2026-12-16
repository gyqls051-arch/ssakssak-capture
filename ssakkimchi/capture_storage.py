from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtGui import QImage

from .settings import get_captures_dir


def captures_dir() -> Path:
    return get_captures_dir()


def save_image(image: QImage, kind: str = "capture") -> Optional[Path]:
    if image is None or image.isNull():
        return None
    try:
        base = captures_dir()
    except OSError:
        return None
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    safe_kind = "".join(c for c in kind if c.isalnum() or c in "-_")
    path = base / f"{stamp}_{safe_kind}.png"
    counter = 1
    while path.exists():
        path = base / f"{stamp}_{safe_kind}_{counter}.png"
        counter += 1
    if image.save(str(path), "PNG"):
        return path
    try:
        path.unlink(missing_ok=True)  # 디스크가 가득 차 쓰다 만 파일
    except OSError:
        pass
    return None
