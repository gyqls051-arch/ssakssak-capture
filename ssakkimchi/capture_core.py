from typing import Optional, Tuple

from PySide6.QtCore import QRect
from PySide6.QtGui import QCursor, QGuiApplication, QImage, QScreen

import mss


def active_screen_info() -> Tuple[Optional[QScreen], QRect, float]:
    """마우스 커서가 있는 모니터의 (screen, 논리 geometry, dpr).

    색 추출·거리 측정처럼 한 화면만 덮는 도구가 쓴다. 영역 선택은 가상 데스크톱 전체를
    한 창으로 덮으면 Qt6가 mouse event를 못 받아 모니터마다 창을 따로 띄운다(region_capture)."""
    cursor = QCursor.pos()
    screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
    if screen is None:
        return None, virtual_desktop_geometry(), 1.0
    return screen, QRect(screen.geometry()), float(screen.devicePixelRatio() or 1.0)


def virtual_desktop_geometry() -> QRect:
    screens = QGuiApplication.screens()
    if not screens:
        return QRect(0, 0, 800, 600)
    rect = QRect(screens[0].geometry())
    for s in screens[1:]:
        rect = rect.united(s.geometry())
    return rect


def grab_qimage(region: dict, sct: Optional[object] = None) -> Optional[QImage]:
    own = sct is None
    if own:
        sct = mss.mss()
    try:
        try:
            shot = sct.grab(region)
        except Exception:
            return None
        return QImage(
            bytes(shot.bgra),
            shot.width,
            shot.height,
            shot.width * 4,
            # 투명도가 있는 형식으로 두면 클립보드의 CF_DIBV5 그림이 저장한 파일과 다르게 읽힌다 (2026-12-28 실측).
            QImage.Format_RGB32,
        ).copy()
    finally:
        if own:
            try:
                sct.close()
            except Exception:
                pass
