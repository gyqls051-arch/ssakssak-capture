import math
from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import ui
from .capture_core import active_screen_info
from .capture_exclude import exclude_from_capture
from .tokens import COLORS


class DistanceOverlay(QWidget):
    measured = Signal(int, int, float)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        # 커서가 있는 모니터 1개만 덮음 (Qt6 듀얼모니터 이슈 회피, region과 동일)
        self._screen, self._virtual_geom, self._dpr = active_screen_info()
        self.setGeometry(self._virtual_geom)
        self._start: Optional[QPoint] = None
        self._cursor = QPoint(0, 0)
        exclude_from_capture(self)

    def begin(self) -> None:
        self._start = None
        self._screen, self._virtual_geom, self._dpr = active_screen_info()
        self.setGeometry(self._virtual_geom)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.grabKeyboard()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.releaseKeyboard()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.hide()
            self.cancelled.emit()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            if self._start is None:
                self._start = event.position().toPoint()
                self._cursor = self._start
                self.update()
            else:
                end = event.position().toPoint()
                dx, dy, dist = self._physical_delta(self._start, end)
                self.hide()
                self.measured.emit(dx, dy, dist)
        elif event.button() == Qt.RightButton:
            self.hide()
            self.cancelled.emit()

    def mouseMoveEvent(self, event) -> None:
        self._cursor = event.position().toPoint()
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(0, 0, 0, 70))

        if self._start is None:
            self._draw_hint(p, "두 점을 클릭해 거리를 재세요 · Esc·우클릭 취소")
            return

        start = self._start
        end = self._cursor
        dx, dy, dist = self._physical_delta(start, end)

        # 밝은 화면과 어두운 화면 모두에서 보이게 잉크색 위에 민트색을 겹친다.
        p.setPen(QPen(QColor(COLORS["ink"]), 5))
        p.drawLine(start, end)
        p.setPen(QPen(QColor(COLORS["mint"]), 2))
        p.drawLine(start, end)

        self._draw_marker(p, start)
        self._draw_marker(p, end)

        self._draw_distance_label(p, end, abs(dx), abs(dy), dist)

    def _physical_delta(self, start: QPoint, end: QPoint) -> tuple:
        """화면의 물리 픽셀 기준 거리. 저장되는 캡처 그림의 픽셀과 같은 단위."""
        dx = int(round((end.x() - start.x()) * self._dpr))
        dy = int(round((end.y() - start.y()) * self._dpr))
        return dx, dy, math.hypot(dx, dy)

    def _draw_marker(self, p: QPainter, pt: QPoint) -> None:
        p.setBrush(QColor(COLORS["mint"]))
        p.setPen(QPen(QColor(COLORS["ink"]), 2))
        p.drawEllipse(pt, 5, 5)

    def _draw_distance_label(self, p: QPainter, near: QPoint, dx: int, dy: int, dist: float) -> None:
        text = f"{int(round(dist))} px   ·   {dx} × {dy}"
        below = near.y() + 64 < self.height()
        ui.paint_capsule(p, text, QPoint(near.x(), near.y() + (36 if below else -36)), self.rect())

    def _draw_hint(self, p: QPainter, text: str) -> None:
        ui.paint_capsule(p, text, QPoint(self.width() // 2, self.height() - 98), self.rect())
