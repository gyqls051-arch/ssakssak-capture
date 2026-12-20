import os
import re
from pathlib import Path
from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QCursor,
    QGuiApplication,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import ui
from .capture_exclude import exclude_from_capture
from .shell_utils import reveal_in_explorer
from .tokens import COLORS, RADIUS


CARD_WIDTH = 440
PADDING = 17
PREVIEW_MAX_H = 240
EDGE_MARGIN = 16
AUTO_DISMISS_MS = 5000

_FILE_STAMP = re.compile(r"^(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})_([A-Za-z0-9-]+)")
_KIND_NAMES = {"region": "부분 캡처", "full": "전체 캡처", "window": "창 캡처", "scroll": "스크롤 캡처"}


def _file_summary(path: Path) -> str:
    """잘려도 방금 저장한 파일임을 알 수 있게 종류와 시각을 앞에 보여 준다."""
    match = _FILE_STAMP.match(path.stem)
    if match is None:
        return path.name
    year, month, day, hour, minute, second, kind = match.groups()
    stamp = f"{year}-{month}-{day} {hour}:{minute}:{second}"
    name = _KIND_NAMES.get(kind)
    return f"{name} · {stamp}" if name else stamp


class CapturePreview(QWidget):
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
        self.setWindowTitle("저장 결과")

        self._file_path: Optional[Path] = None

        self._build_ui()
        # 미리보기가 떠 있는 동안 다시 캡처하거나 녹화해도 찍히지 않게 한다.
        exclude_from_capture(self)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(180)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self._fade_out)

    def _build_ui(self) -> None:
        inner = QVBoxLayout(self)
        inner.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
        inner.setSpacing(12)

        top_row = QHBoxLayout()
        self._title = ui.label("저장 완료", 19, 840, wrap=True)
        top_row.addWidget(self._title, 1)
        self._close_btn = ui.icon_button("close", "닫기")
        self._close_btn.clicked.connect(self._fade_out)
        top_row.addWidget(self._close_btn, alignment=Qt.AlignTop)
        inner.addLayout(top_row)

        self._image_label = QLabel()
        self._image_label.setAlignment(Qt.AlignCenter)
        self._image_label.setAccessibleName("캡처한 그림 미리보기")
        self._image_label.setStyleSheet(
            f"background: {COLORS['soft']}; border-radius: {RADIUS['image']}px;")
        inner.addWidget(self._image_label)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        self._meta = ui.ElidedLabel("", 14)
        bottom.addWidget(self._meta, 1)
        self._open_btn = ui.button("저장 폴더 열기", "soft", icon="folder")
        self._open_btn.clicked.connect(self._open_folder)
        bottom.addWidget(self._open_btn, alignment=Qt.AlignBottom)
        inner.addLayout(bottom)

    def paintEvent(self, _event) -> None:
        ui.paint_panel(self, "paper", RADIUS["dialog"])

    def show_capture(self, image: QImage, file_path: Optional[Path], label: str = "저장 완료",
                     saved_elsewhere: bool = False) -> None:
        self._file_path = file_path
        self._title.setText(label if file_path is not None else "파일로 저장하지 못했습니다")

        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        room = screen.availableGeometry().size() if screen is not None else QSize(1920, 1040)
        # 작은 화면에서는 그림이 일하는 자리를 덮지 않게 함께 줄어든다.
        width = min(CARD_WIDTH, max(300, room.width() // 3))
        self.setFixedWidth(width)
        self._show_image(image, QSize(width - PADDING * 2, min(PREVIEW_MAX_H, room.height() // 4)))

        if file_path is not None:
            text = f"{_file_summary(file_path)}\n{file_path.name}"
            if saved_elsewhere:
                text = f"지정한 폴더를 쓸 수 없어 기본 폴더에 저장됨\n{file_path.parent}\n{text}"
            self._meta.setText(f"{text}\n클립보드에도 복사됨")
            self._open_btn.show()
        else:
            self._meta.setText("저장 폴더와 남은 용량을 확인해 주세요\n클립보드에는 복사됨")
            self._open_btn.show()

        self.layout().activate()
        self.setFixedHeight(self.layout().totalHeightForWidth(width))
        self._place_bottom_right(screen)

        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
            self.raise_()
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(1.0)
        self._fade.start()

        self._dismiss_timer.start(AUTO_DISMISS_MS)

    def _show_image(self, image: QImage, room: QSize) -> None:
        """비율을 지켜 줄이고 모서리를 둥글린다. 작은 그림은 키우지 않는다."""
        ratio = self.devicePixelRatioF()
        pixels = room * ratio
        fits = image.width() <= pixels.width() and image.height() <= pixels.height()
        pix = QPixmap.fromImage(image if fits else image.scaled(
            pixels, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        rounded = QPixmap(pix.size())
        rounded.fill(Qt.transparent)
        p = QPainter(rounded)
        p.setRenderHint(QPainter.Antialiasing, True)
        radius = min(RADIUS["image"] * ratio, pix.width() / 6, pix.height() / 6)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(rounded.rect()), radius, radius)
        p.setClipPath(clip)
        p.drawPixmap(0, 0, pix)
        p.end()
        rounded.setDevicePixelRatio(ratio)
        self._image_label.setPixmap(rounded)
        self._image_label.setFixedSize(room.width(), max(64, round(pix.height() / ratio)))

    def _place_bottom_right(self, screen=None) -> None:
        # 캡처한 모니터(커서가 있는 화면)에 띄운다. 보조 모니터에서 캡처해도 결과를 바로 본다.
        screen = screen or QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        x = avail.x() + avail.width() - self.width() - EDGE_MARGIN
        y = avail.y() + avail.height() - self.height() - EDGE_MARGIN
        self.move(x, y)

    def _open_folder(self) -> None:
        if self._file_path is not None:
            reveal_in_explorer(self._file_path)
            return
        from .settings import get_captures_dir
        try:
            folder = get_captures_dir()
        except OSError:
            return
        try:
            os.startfile(str(folder))
        except OSError:
            pass

    def _fade_out(self) -> None:
        self._dismiss_timer.stop()
        if not self.isVisible():
            return
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self._after_fade, Qt.SingleShotConnection)
        self._fade.start()

    def _after_fade(self) -> None:
        # 사라지는 도중에 새 캡처가 나타나면 그대로 둔다.
        if self._fade.endValue() == 0.0:
            self.hide()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._fade_out()
