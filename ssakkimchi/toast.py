from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    Qt,
    QTimer,
)
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent, QCursor, QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from . import ui
from .capture_exclude import exclude_from_capture
from .icons import render_pixmap
from .tokens import ANIM_TOAST_MS, COLORS, RADIUS, TOAST_DURATION_MS

MAX_TEXT_WIDTH = 520


class Toast(QWidget):
    _instance: "Toast | None" = None

    @classmethod
    def show_text(cls, text: str, duration_ms: int = TOAST_DURATION_MS, done: bool = False) -> None:
        """done이면 앞에 확인 표시를 붙인다."""
        if cls._instance is None:
            cls._instance = Toast()
        cls._instance.display(text, duration_ms, done)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._mark = QLabel()
        self._mark.setFixedSize(20, 20)
        ratio = self.devicePixelRatioF()
        check = render_pixmap("check", round(20 * ratio), COLORS["on_ink"])
        check.setDevicePixelRatio(ratio)
        self._mark.setPixmap(check)
        self._label = ui.label("", 15, 560, "on_ink")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(12)
        layout.addWidget(self._mark, alignment=Qt.AlignTop)
        layout.addWidget(self._label)
        # 스크롤 캡처·녹화 중에 띄우는 안내가 결과물에 찍히지 않게 한다.
        exclude_from_capture(self)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(ANIM_TOAST_MS)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)

    def paintEvent(self, _event) -> None:
        ui.paint_panel(self, "ink", RADIUS["toast"], "line_on_ink")

    def display(self, text: str, duration_ms: int, done: bool = False) -> None:
        self._mark.setVisible(done)
        # 띄어쓰기가 없는 긴 경로도 폴더 사이에서 줄을 바꾼다.
        self._label.setText(text.replace("\\", "\\​"))
        self._label.setWordWrap(False)
        self._label.setMinimumWidth(0)
        self._label.setMaximumWidth(MAX_TEXT_WIDTH)
        if self._label.sizeHint().width() > MAX_TEXT_WIDTH:
            self._label.setWordWrap(True)
            self._label.setMinimumWidth(MAX_TEXT_WIDTH)
        self.layout().activate()
        self.resize(self.layout().totalSizeHint())
        if self._label.wordWrap():
            self.resize(self.width(), self.layout().totalHeightForWidth(self.width()))
        self._place()
        self.setWindowOpacity(0.0)
        self.show()
        self._fade.stop()
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()
        self._hide_timer.start(duration_ms)
        # 초점은 옮기지 않고 화면 낭독기에만 알린다.
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self, text))

    def _fade_out(self) -> None:
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self._on_hidden, Qt.SingleShotConnection)
        self._fade.start()

    def _on_hidden(self) -> None:
        if self._fade.endValue() == 0.0:
            self.hide()

    def _place(self) -> None:
        # 캡처한 모니터(커서가 있는 화면)에 띄운다.
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        x = avail.x() + (avail.width() - self.width()) // 2
        y = avail.y() + avail.height() - self.height() - 64
        self.move(x, max(avail.y() + 8, y))
