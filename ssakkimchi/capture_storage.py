import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtGui import QImage

from .settings import get_captures_dir


def captures_dir() -> Path:
    return get_captures_dir()


def _new_path(base: Path, stamp: str, kind: str) -> Path:
    # 꼬리가 있어 1.0.7 이하가 같은 초에 저장해도 겹치지 않는다.
    return base / f"{stamp}_{kind}_{uuid.uuid4().hex[:6]}.png"


def save_image(image: QImage, kind: str = "capture") -> Optional[Path]:
    if image is None or image.isNull():
        return None
    try:
        base = captures_dir()
    except OSError:
        return None
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    safe_kind = "".join(c for c in kind if c.isalnum() or c in "-_")
    while True:
        path = _new_path(base, stamp, safe_kind)
        # 임시 이름에 다 쓴 뒤 최종 이름으로 바꾼다. 중간에 꺼져도 최종 이름의 반쪽 파일이 남지 않는다.
        temp = path.with_name(f".{path.name}.part")
        try:
            temp.open("xb").close()
            break
        except FileExistsError:
            continue
        except OSError:
            return None
    if image.save(str(temp), "PNG"):
        try:
            while True:
                try:
                    # Windows의 rename은 최종 이름이 이미 있으면 바꾸지 않고 FileExistsError를 낸다.
                    os.rename(temp, path)
                    return path
                except FileExistsError:
                    path = _new_path(base, stamp, safe_kind)
        except OSError:
            pass
    try:
        temp.unlink(missing_ok=True)  # 디스크가 가득 차 쓰다 만 파일
    except OSError:
        pass
    return None
