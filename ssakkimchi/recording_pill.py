"""녹화 중에 화면 위쪽에 떠 있는 작은 표시. 시간과 정지 단추만 있다.

모달이 아니고, 도크와 별개의 항상-위 표시. 캡처·녹화 결과에는 찍히지 않는다.
전역 정지 단축키는 app.py가 맡는다."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from . import ui
from .capture_exclude import exclude_from_capture
from .icons import make_icon
from .tokens import COLORS


class _Dot(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(12, 12)
        self.on = True

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setOpacity(1.0 if self.on else 0.3)
        p.setBrush(QColor(COLORS["rec"]))
        p.drawEllipse(self.rect())


class RecordingPill(QWidget):
    stop_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setProperty("darkSurface", True)
        self.setWindowTitle("녹화 중")
        self.setFixedHeight(54)

        row = QHBoxLayout(self)
        row.setContentsMargins(22, 8, 8, 8)
        row.setSpacing(12)
        self._dot = _Dot()
        row.addWidget(self._dot)
        self._what = ui.label("녹화 중", 17, 760, "on_ink")
        row.addWidget(self._what)
        self._time = ui.label("00:00", 17, 760, "on_ink")
        row.addWidget(self._time)
        row.addSpacing(4)

        self._stop_btn = ui.icon_button("stop", "녹화 정지", size=38, glyph=18)
        self._stop_btn.setIcon(make_icon("stop", size=18, color=COLORS["on_ink"]))
        self._stop_btn.setStyleSheet(
            f"QToolButton {{ background: {COLORS['stop']}; border: none; border-radius: 19px; }}"
            f"QToolButton:hover {{ background: {COLORS['stop_hover']}; }}")
        self._stop_btn.clicked.connect(lambda: self.stop_clicked.emit())
        row.addWidget(self._stop_btn)

        self._blink = QTimer(self)
        self._blink.setInterval(550)
        self._blink.timeout.connect(self._toggle_dot)
        exclude_from_capture(self)

    def paintEvent(self, _event) -> None:
        ui.paint_panel(self, "ink", self.height() / 2 - 1, "line_on_ink")

    def show_for(self, mode: str, region: QRect | None = None) -> None:
        self._what.setText("GIF 녹화 중" if mode == "gif" else "녹화 중")
        self._stop_btn.show()
        self.layout().setContentsMargins(22, 8, 8, 8)
        self._time.show()
        self.update_elapsed(0)
        self._dot.on = True
        self.adjustSize()
        self._place_smart(region)
        self.show()
        self.raise_()
        self._blink.start()

    def show_saving(self) -> None:
        """정지를 누른 뒤 저장과 변환이 끝날 때까지."""
        self._what.setText("저장하는 중…")
        self._time.hide()
        self._stop_btn.hide()
        self.layout().setContentsMargins(22, 8, 22, 8)
        middle = self.geometry().center().x()
        self.adjustSize()
        self.move(middle - self.width() // 2, self.y())

    def update_elapsed(self, seconds: int) -> None:
        text = f"{seconds // 60:02d}:{seconds % 60:02d}"
        # 숫자 폭이 달라 표시가 좌우로 흔들리지 않게 가장 넓은 숫자 폭으로 잡아 둔다.
        self._time.setMinimumWidth(QFontMetrics(self._time.font()).horizontalAdvance("0" * (len(text) - 1) + ":") + 2)
        self._time.setText(text)

    def hide_pill(self) -> None:
        self._blink.stop()
        self.hide()

    def _toggle_dot(self) -> None:
        self._dot.on = not self._dot.on
        self._dot.update()

    def _place_smart(self, region: QRect | None) -> None:
        """녹화 영역과 안 겹치게, 영역이 있는 화면 위에 배치.

        - 영역이 있는 화면을 우선 (멀티모니터)
        - 영역 위쪽 24px 자리가 있으면 거기, 아니면 아래쪽
        - 그것도 안 되면 화면 상단 24px (영역 폭만큼 가로 중앙 회피)
        """
        target_screen = QGuiApplication.primaryScreen()
        if region is not None and not region.isEmpty():
            probe = QPoint(region.center())
            screen_at = QGuiApplication.screenAt(probe)
            if screen_at is not None:
                target_screen = screen_at
        if target_screen is None:
            return
        avail = target_screen.availableGeometry()

        w = self.width()
        h = self.height()

        if region is not None and not region.isEmpty():
            cx = region.center().x() - w // 2
            cx = max(avail.x() + 8, min(cx, avail.x() + avail.width() - w - 8))
            above_y = region.y() - h - 12
            below_y = region.y() + region.height() + 12
            if above_y >= avail.y() + 8:
                self.move(cx, above_y)
                return
            if below_y + h <= avail.y() + avail.height() - 8:
                self.move(cx, below_y)
                return
            x = avail.x() + (avail.width() - w) // 2
            if region.contains(QPoint(x + w // 2, avail.y() + 24 + h // 2)):
                x = avail.x() + avail.width() - w - 16
            self.move(x, avail.y() + 24)
            return

        x = avail.x() + (avail.width() - w) // 2
        self.move(x, avail.y() + 24)
