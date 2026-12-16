from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    Qt,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import ui
from .capture_exclude import exclude_from_capture
from .tokens import RADIUS


GAP_PX = 10


class DockHoverLabel(QWidget):
    """도크 단추의 이름과 설명. 마우스를 올리거나 키보드로 옮겨 가면 보인다."""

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

        box = QVBoxLayout(self)
        box.setContentsMargins(16, 10, 16, 11)
        box.setSpacing(2)
        self._name = ui.label("", 15, 760, "on_ink")
        self._desc = ui.label("", 13, 560, "mute_on_ink")
        box.addWidget(self._name)
        box.addWidget(self._desc)
        exclude_from_capture(self)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(140)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)

    def paintEvent(self, _event) -> None:
        ui.paint_panel(self, "ink", RADIUS["toast"], "line_on_ink")

    def show_for(self, name: str, description: str, anchor_global: QPoint, side: str = "left") -> None:
        if not name:
            self.hide_immediate()
            return
        self._name.setText(name)
        self._desc.setText(description)
        self._desc.setVisible(bool(description))
        self.layout().activate()
        self.resize(self.layout().totalSizeHint())

        if side == "right":
            x = anchor_global.x() + GAP_PX
            y = anchor_global.y() - self.height() // 2
        elif side == "below":
            x = anchor_global.x() - self.width() // 2
            y = anchor_global.y() + GAP_PX
        elif side == "above":
            x = anchor_global.x() - self.width() // 2
            y = anchor_global.y() - self.height() - GAP_PX
        else:
            x = anchor_global.x() - self.width() - GAP_PX
            y = anchor_global.y() - self.height() // 2

        screen = QGuiApplication.screenAt(anchor_global) or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = max(avail.x() + 4, min(x, avail.x() + avail.width() - self.width() - 4))
            y = max(avail.y() + 4, min(y, avail.y() + avail.height() - self.height() - 4))
        self.move(x, y)

        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
            self.raise_()
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(1.0)
        self._fade.start()

    def hide_animated(self) -> None:
        if not self.isVisible():
            return
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self._after_fade, Qt.SingleShotConnection)
        self._fade.start()

    def hide_immediate(self) -> None:
        self._fade.stop()
        self.hide()

    def _after_fade(self) -> None:
        if self._fade.endValue() == 0.0:
            self.hide()
