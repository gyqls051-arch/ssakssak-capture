"""안내 창이 캡처·녹화 화면에 찍히지 않게 한다 (Windows 10 2004 이상).

지원하지 않는 Windows에서는 아무 일도 하지 않는다(예전처럼 찍힐 수 있음)."""
from __future__ import annotations

import ctypes
import sys

from PySide6.QtGui import QGuiApplication


_WDA_EXCLUDEFROMCAPTURE = 0x11


def exclude_from_capture(widget) -> bool:
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return False
    try:
        call = ctypes.windll.user32.SetWindowDisplayAffinity
        call.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        call.restype = ctypes.c_int
        return bool(call(int(widget.winId()), _WDA_EXCLUDEFROMCAPTURE))
    except Exception:
        return False
