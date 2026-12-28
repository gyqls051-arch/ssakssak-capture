from dataclasses import dataclass
from typing import List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFontMetrics,
    QGuiApplication,
    QMouseEvent,
    QPainter,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import os
import subprocess

from . import ui
from .capture_exclude import exclude_from_capture
from .settings import get_captures_dir, set_captures_dir
from .toast import Toast

from .hover_label import DockHoverLabel
from .icons import app_icon, make_icon
from .tuck_strip import MAX_LENGTH, STRIP_THICKNESS, TuckStripWindow
from .tokens import APP_NAME, COLORS, DOCK_EDGE_MARGIN, RADIUS


@dataclass(frozen=True)
class DockSize:
    """도크 한 벌의 치수. 화면에 다 들어가는 것 가운데 가장 큰 것을 쓴다."""

    labels: bool
    button: int      # 가로 도크에서는 단추 높이, 세로 도크에서는 단추 높이
    width: int       # 세로 도크의 단추 폭. 가로 도크에서는 글자 폭에 맞춘다
    icon: int
    text: int
    logo: int
    padding: int
    gap: int
    separator: int
    lanes: int = 1   # 작은 화면에서는 단추를 여러 줄로 나눈다


_HORIZONTAL = (
    DockSize(True, 70, 0, 25, 14, 46, 12, 3, 13),
    DockSize(False, 44, 44, 24, 0, 36, 8, 2, 11),
    *(DockSize(False, 34, 34, 20, 0, 30, 7, 0, 7, lanes) for lanes in (1, 2, 3)),
)
_VERTICAL = (
    DockSize(True, 57, 92, 23, 13, 44, 10, 2, 11),
    DockSize(False, 44, 44, 24, 0, 36, 8, 2, 11),
    *(DockSize(False, 32, 32, 19, 0, 28, 7, 0, 7, lanes) for lanes in (1, 2, 3, 4)),
)
_TUCK = 32


class DockHandle(QWidget):
    """앱 아이콘. 여기나 도크의 빈 곳을 끌어 옮긴다."""

    def __init__(self, size: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.SizeAllCursor)
        self.setToolTip("끌어서 옮기기 · 우클릭하면 메뉴")
        self.setAccessibleName(APP_NAME)

    def paintEvent(self, event) -> None:
        pix = app_icon().pixmap(self.size(), self.devicePixelRatioF())
        QPainter(self).drawPixmap(self.rect(), pix)


@dataclass
class DockItem:
    key: str
    icon: str
    name: str = ""
    description: str = ""
    checkable: bool = False


class IconButton(QPushButton):
    hovered_in = Signal(object)
    hovered_out = Signal(object)

    def __init__(self, item: DockItem, size: DockSize, width: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._item = item
        self._size = size
        self._is_hover = False
        self.setFixedSize(width, size.button)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(item.name)
        self.setAccessibleDescription(item.description)
        self.setCheckable(item.checkable)
        self._radius = min(RADIUS["button"], size.button // 3)
        self.setProperty("ring", self._radius)
        self._icon = make_icon(item.icon, size=size.icon)

    @property
    def item(self) -> DockItem:
        return self._item

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if self.isChecked() or self.isDown():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(COLORS["mint"]))
            p.drawRoundedRect(self.rect(), self._radius, self._radius)
        elif self._is_hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(COLORS["soft"]))
            p.drawRoundedRect(self.rect(), self._radius, self._radius)
        s = self._size
        text_font = ui.font(s.text, 710) if s.labels else None
        text_h = QFontMetrics(text_font).height() if s.labels else 0
        between = (6 if s.text >= 14 else 3) if s.labels else 0
        top = (self.height() - s.icon - between - text_h) // 2
        self._icon.paint(p, QRect((self.width() - s.icon) // 2, top, s.icon, s.icon))
        if s.labels:
            p.setFont(text_font)
            p.setPen(QColor(COLORS["ink"]))
            p.drawText(QRect(0, top + s.icon + between, self.width(), text_h), Qt.AlignCenter, self._item.name)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._is_hover = True
        self.update()
        self.hovered_in.emit(self)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._is_hover = False
        self.update()
        self.hovered_out.emit(self)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        if event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason):
            self.hovered_in.emit(self)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if not self._is_hover:
            self.hovered_out.emit(self)


class Dock(QWidget):
    item_clicked = Signal(str)
    tucked = Signal()
    quit_requested = Signal()
    hide_requested = Signal()
    hotkey_settings_requested = Signal()
    prtsc_takeover_requested = Signal()
    prtsc_release_requested = Signal()
    about_requested = Signal()
    update_settings_requested = Signal()
    state_changed = Signal()

    ITEMS: List[DockItem] = [
        DockItem("full", "full", "전체 캡처", "화면 전체를 한 번에 클립보드로"),
        DockItem("region", "region", "부분 캡처", "드래그한 영역만 캡처"),
        DockItem("window", "window", "창 캡처", "선택한 창만 깔끔하게"),
        DockItem("scroll", "scroll", "스크롤 캡처", "긴 페이지를 이어붙여서"),
        DockItem("__sep__", ""),
        DockItem("record", "record", "화면 녹화", "드래그한 영역을 MP4로 녹화 · 소리 없음", checkable=True),
        DockItem("gif", "gif", "GIF 녹화", "짧은 동작을 부드러운 GIF로", checkable=True),
        DockItem("__sep__", ""),
        DockItem("color", "color", "색 추출", "화면 어디서든 픽셀 컬러", checkable=True),
        DockItem("distance", "distance", "거리 측정", "두 지점 사이 픽셀 거리"),
        DockItem("ocr", "ocr", "OCR", "이미지 속 글자를 텍스트로"),
        DockItem("__sep__", ""),
        DockItem("layout", "to_vertical", "세로 전환", "도크를 화면 옆으로 세웁니다"),
        DockItem("settings", "gear", "설정", "저장 폴더 · 단축키 · 업데이트"),
    ]
    _LAYOUT_WHEN_VERTICAL = DockItem("layout", "to_horizontal", "가로 전환", "도크를 화면 위로 눕힙니다")

    MODE_PINNED = "pinned"
    MODE_TUCKED = "tucked"
    MODE_PEEKED = "peeked"
    TUCK_VISIBLE = STRIP_THICKNESS
    PEEK_LEAVE_DELAY_MS = 800
    PEEK_BUFFER_PX = 18
    DOCK_FADE_MS = 160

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

        self._buttons: dict[str, IconButton] = {}
        self._drag_from: Optional[tuple] = None
        self._mode = self.MODE_PINNED
        self._edge = "right"
        self._placed = False  # 위치가 정해지기 전에는 변의 가운데에 둔다
        self._auto_tuck_paused = False

        self._snap_anim = QPropertyAnimation(self, b"pos", self)
        self._snap_anim.setDuration(180)
        self._snap_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(self.DOCK_FADE_MS)
        self._fade_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._strip = TuckStripWindow()
        self._strip.hover_enter.connect(self._on_strip_hover)
        self._strip.context_menu_requested.connect(self._show_handle_menu)

        self._cursor_timer = QTimer(self)
        self._cursor_timer.setInterval(80)
        self._cursor_timer.timeout.connect(self._poll_cursor)

        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(self.PEEK_LEAVE_DELAY_MS)
        self._leave_timer.timeout.connect(self._on_peek_leave)

        self._hover_label = DockHoverLabel()
        self._hovered_button: Optional[IconButton] = None
        self._label_hide_timer = QTimer(self)
        self._label_hide_timer.setSingleShot(True)
        self._label_hide_timer.setInterval(600)
        self._label_hide_timer.timeout.connect(self._maybe_hide_label)

        self._build_ui()
        exclude_from_capture(self)

    def orientation(self) -> str:
        return "horizontal" if self._edge in ("top", "bottom") else "vertical"

    def _item_for(self, item: DockItem) -> DockItem:
        if item.key == "layout" and self.orientation() == "vertical":
            return self._LAYOUT_WHEN_VERTICAL
        return item

    def _groups(self) -> List[List[DockItem]]:
        groups: List[List[DockItem]] = [[]]
        for item in self.ITEMS:
            if item.key == "__sep__":
                groups.append([])
            else:
                groups[-1].append(self._item_for(item))
        return groups

    def _button_width(self, item: DockItem, size: DockSize) -> int:
        if size.labels and self.orientation() == "horizontal":
            return QFontMetrics(ui.font(size.text, 710)).horizontalAdvance(item.name) + 26
        return size.width

    def _length(self, size: DockSize) -> int:
        """이 치수로 만들었을 때 도크의 긴 쪽 길이."""
        horizontal = self.orientation() == "horizontal"
        total = size.logo + _TUCK * 2 + size.padding * 2 + (2 * 8 if horizontal and size.labels else 0)
        parts = 3  # 앱 아이콘, 접기 단추, 끄기 단추
        for group in self._groups():
            if size.labels and horizontal:
                rows = [self._button_width(item, size) for item in group]
            else:
                rows = [size.button] * -(-len(group) // size.lanes)
            total += sum(rows)
            parts += len(rows)
        separators = len(self._groups())  # 그룹 사이 + 접기·끄기 단추 사이
        return total + separators * size.separator + size.gap * (parts + separators - 1)

    def _best_size(self, screen=None) -> DockSize:
        sizes = _HORIZONTAL if self.orientation() == "horizontal" else _VERTICAL
        screen = screen or self._current_screen()
        if screen is None:
            return sizes[0]
        avail = screen.availableGeometry()
        room = (avail.width() if self.orientation() == "horizontal" else avail.height()) - 16
        return next((s for s in sizes if self._length(s) <= room), sizes[-1])

    def _refit(self, screen=None) -> bool:
        """놓일 화면이 달라져 다른 치수가 맞으면 다시 만든다."""
        if self._best_size(screen) == self._size:
            return False
        checked = [k for k, b in self._buttons.items() if b.isChecked()]
        self._build_ui(screen)
        for key in checked:
            self._buttons[key].setChecked(True)
        return True

    def _build_ui(self, screen=None) -> None:
        if self.layout() is not None:
            old_layout = self.layout()
            while old_layout.count() > 0:
                item = old_layout.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()

        self._root = QWidget(self)
        if self.layout() is None:
            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)
        else:
            outer = self.layout()
        outer.addWidget(self._root)

        size = self._size = self._best_size(screen)
        is_vertical = self.orientation() == "vertical"
        direction = QBoxLayout.TopToBottom if is_vertical else QBoxLayout.LeftToRight
        column = QBoxLayout(direction, self._root)
        column.setContentsMargins(size.padding, size.padding, size.padding, size.padding)
        column.setSpacing(size.gap)
        cross_align = Qt.AlignHCenter if is_vertical else Qt.AlignVCenter

        self._handle = DockHandle(size.logo)
        if size.labels and not is_vertical:
            column.addSpacing(5)
        column.addWidget(self._handle, alignment=cross_align)
        if size.labels and not is_vertical:
            column.addSpacing(11 - size.gap)

        self._buttons = {}
        for number, group in enumerate(self._groups()):
            if number:
                column.addWidget(self._make_separator(is_vertical, size), alignment=cross_align)
            grid = QGridLayout()
            grid.setSpacing(size.gap)
            for i, item in enumerate(group):
                btn = IconButton(item, size, self._button_width(item, size))
                btn.clicked.connect(lambda _=False, k=item.key: self.item_clicked.emit(k))
                btn.hovered_in.connect(self._on_button_hover_in)
                btn.hovered_out.connect(self._on_button_hover_out)
                along, lane = divmod(i, size.lanes)
                grid.addWidget(btn, *((along, lane) if is_vertical else (lane, along)))
                self._buttons[item.key] = btn
            column.addLayout(grid)

        self._tuck_btn = ui.icon_button("chevron_right", "가장자리에 숨기기", size=_TUCK, glyph=18)
        self._tuck_btn.clicked.connect(self.toggle_tuck)
        column.addWidget(self._tuck_btn, alignment=cross_align)

        column.addWidget(self._make_separator(is_vertical, size), alignment=cross_align)
        self._quit_btn = ui.icon_button("close", f"{APP_NAME} 끄기", size=_TUCK, glyph=18)
        self._quit_btn.clicked.connect(self.quit_requested.emit)
        column.addWidget(self._quit_btn, alignment=cross_align)
        self._update_tuck_button()

        column.addStretch(1)
        # 도크가 보이는 중에 방향을 바꾸면 새 내용이 아직 숨은 상태라 크기가 0으로 계산된다.
        self._root.show()
        lane = size.width if is_vertical else size.button
        across = lane * size.lanes + size.gap * (size.lanes - 1) + size.padding * 2
        along = self._length(size)
        self.setFixedSize(*((across, along) if is_vertical else (along, across)))

    def _make_separator(self, vertical: bool, size: DockSize) -> QWidget:
        sep = QWidget()
        long_side = 37 if size.labels else 22
        sep.setFixedSize(*((long_side, size.separator) if vertical else (size.separator, long_side)))
        box = QHBoxLayout(sep)
        box.setContentsMargins(0, 0, 0, 0)
        line = QWidget()
        line.setFixedSize(*((long_side, 1) if vertical else (1, long_side)))
        line.setStyleSheet(f"background: {COLORS['separator']};")
        box.addWidget(line, alignment=Qt.AlignCenter)
        return sep

    def paintEvent(self, _event) -> None:
        # 모서리 바깥은 완전히 투명해서 아래 창을 그대로 누를 수 있다.
        ui.paint_panel(self, "paper", min(RADIUS["dock"], min(self.width(), self.height()) / 2 - 1))

    # 아이콘이나 빈 곳을 끌어 옮긴다. 단추는 왼쪽 클릭을 스스로 처리하고 우클릭만 넘긴다.
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_from = (self.pos(), event.globalPosition().toPoint())
        elif event.button() == Qt.RightButton:
            self._show_handle_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None and event.buttons() & Qt.LeftButton:
            window, mouse = self._drag_from
            self.move(window + event.globalPosition().toPoint() - mouse)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self._drag_from is not None:
            self._drag_from = None
            self._snap_to_nearest_edge()

    def contextMenuEvent(self, event) -> None:
        # 마우스 우클릭은 위에서 이미 열었다. 여기서는 키보드의 메뉴 키만 받는다.
        if event.reason() == event.Reason.Keyboard:
            at = self.focusWidget() or self._handle
            self._show_handle_menu(at.mapToGlobal(at.rect().center()))

    def set_active(self, key: str, active: bool) -> None:
        btn = self._buttons.get(key)
        if btn is not None and btn.isCheckable():
            btn.setChecked(active)

    def reset_active(self) -> None:
        for btn in self._buttons.values():
            if btn.isCheckable():
                btn.setChecked(False)

    def is_pinned(self) -> bool:
        return self._mode == self.MODE_PINNED

    def is_tucked(self) -> bool:
        return self._mode == self.MODE_TUCKED

    def set_auto_tuck_paused(self, paused: bool) -> None:
        self._auto_tuck_paused = paused
        if paused:
            self._leave_timer.stop()

    def state(self) -> dict:
        """다음 실행에 되살릴 상태: 변, 변 위의 위치(0~1), 모니터, 숨김 여부."""
        out = {"edge": self._edge, "offset": 0.5, "tucked": self._mode != self.MODE_PINNED}
        screen = self._current_screen()
        if screen is None:
            return out
        avail, geom = screen.availableGeometry(), screen.geometry()
        # 끌어다 놓은 뒤 움직이는 중이어도 도착할 자리를 저장한다.
        pos = self._pinned_pos()
        if self.orientation() == "vertical":
            room, value = avail.height() - self.height(), pos.y() - avail.y()
        else:
            room, value = avail.width() - self.width(), pos.x() - avail.x()
        if room > 0:
            out["offset"] = round(max(0.0, min(1.0, value / room)), 4)
        out["screen"] = {"name": screen.name(), "x": geom.x(), "y": geom.y()}
        return out

    def restore_state(self, state: dict) -> None:
        """저장된 상태로 되돌린다. 그 모니터가 없으면 주 모니터의 같은 변에 놓는다."""
        edge = state.get("edge")
        if edge not in ("left", "right", "top", "bottom"):
            return
        saved = state.get("screen") or {}
        same_name = [s for s in QGuiApplication.screens() if s.name() == saved.get("name")]
        exact = [s for s in same_name
                 if (s.geometry().x(), s.geometry().y()) == (saved.get("x"), saved.get("y"))]
        screen = (exact or same_name or [QGuiApplication.primaryScreen()])[0]
        turned = (edge in ("top", "bottom")) != (self.orientation() == "horizontal")
        self._edge = edge
        if turned:
            self._build_ui(screen)
        else:
            self._refit(screen)
        if screen is not None:
            avail = screen.availableGeometry()
            offset = state.get("offset", 0.5)
            x = avail.x() + int(round((avail.width() - self.width()) * offset))
            y = avail.y() + int(round((avail.height() - self.height()) * offset))
            if edge == "left":
                x = avail.x()
            elif edge == "right":
                x = avail.x() + avail.width() - self.width()
            elif edge == "top":
                y = avail.y()
            else:
                y = avail.y() + avail.height() - self.height()
            # 해상도가 작아져 도크가 화면보다 크면 시작 모서리를 맞춘다.
            self.move(max(avail.x(), x), max(avail.y(), y))
            self._placed = True
            self.move(self._pinned_pos())
        if state.get("tucked"):
            self._mode = self.MODE_TUCKED
        self._update_tuck_button()

    def is_shown(self) -> bool:
        return self.isVisible() or self._strip.isVisible()

    def hide_all(self) -> None:
        """도크와 숨김 손잡이를 함께 숨긴다 (캡처 직전 · 도크 닫기)."""
        self._strip.hide_immediate()
        self.hide()

    def show_anchored(self) -> None:
        if self._mode == self.MODE_TUCKED:
            self._show_strip_at_current_screen()
            return
        self._refit()  # 숨어 있는 동안 해상도나 배율이 바뀌었을 수 있다
        target = self._pinned_pos()
        self._placed = True
        self.move(target)
        self._fade_anim.stop()
        self.setWindowOpacity(1.0)
        self.show()
        self.raise_()
        if self._mode == self.MODE_PEEKED:
            # 캡처하느라 숨으면서 멈춘 커서 감시를 다시 켜야 도크가 다시 숨는다.
            self._cursor_timer.start()

    def anchor_to_screen_edge(self) -> None:
        self.move(self._pinned_pos())

    def toggle_tuck(self) -> None:
        if self._mode == self.MODE_PINNED:
            self._enter_tucked(animated=True)
        else:
            self._enter_pinned(animated=True)
        self.state_changed.emit()

    def peek(self) -> None:
        if self._mode == self.MODE_TUCKED:
            self._enter_peeked()

    def _show_strip_at_current_screen(self) -> None:
        pos = self._tucked_pos()
        self._strip.show_at(pos.x(), pos.y(), self._strip_cross_length(), edge=self._edge)

    def _current_screen(self):
        geom = self.geometry()
        if not geom.isEmpty():
            probe = QPoint(geom.x(), geom.y() + geom.height() // 2)
            s = QGuiApplication.screenAt(probe)
            if s is not None:
                return s
        if self.isVisible():
            s = self.screen()
            if s is not None:
                return s
        return QGuiApplication.primaryScreen()

    def _pinned_pos(self, center: bool = False) -> QPoint:
        screen = self._current_screen()
        if screen is None:
            return QPoint(0, 0)
        avail = screen.availableGeometry()

        if self._edge == "left":
            x = avail.x() + DOCK_EDGE_MARGIN
            y = self._clamp_y(avail, center)
        elif self._edge == "right":
            x = avail.x() + avail.width() - self.width() - DOCK_EDGE_MARGIN
            y = self._clamp_y(avail, center)
        elif self._edge == "top":
            x = self._clamp_x(avail, center)
            y = avail.y() + DOCK_EDGE_MARGIN
        else:
            x = self._clamp_x(avail, center)
            y = avail.y() + avail.height() - self.height() - DOCK_EDGE_MARGIN
        return QPoint(x, y)

    def _clamp_y(self, avail, center: bool) -> int:
        if center or not self._placed:
            return avail.y() + (avail.height() - self.height()) // 2
        return max(avail.y() + 8, min(self.y(), avail.y() + avail.height() - self.height() - 8))

    def _clamp_x(self, avail, center: bool) -> int:
        if center or not self._placed:
            return avail.x() + (avail.width() - self.width()) // 2
        return max(avail.x() + 8, min(self.x(), avail.x() + avail.width() - self.width() - 8))

    def _tucked_pos(self) -> QPoint:
        screen = self._current_screen()
        if screen is None:
            return QPoint(0, 0)
        avail = screen.availableGeometry()
        pinned = self._pinned_pos()

        length = self._strip_cross_length()
        x = pinned.x() + (self.width() - length) // 2
        y = pinned.y() + (self.height() - length) // 2
        if self._edge == "left":
            return QPoint(avail.x(), y)
        if self._edge == "right":
            return QPoint(avail.x() + avail.width() - self.TUCK_VISIBLE, y)
        if self._edge == "top":
            return QPoint(x, avail.y())
        return QPoint(x, avail.y() + avail.height() - self.TUCK_VISIBLE)

    def _strip_origin(self) -> QPoint:
        return self._tucked_pos()

    def _strip_cross_length(self) -> int:
        # 도크 길이만큼 길면 창 가장자리의 스크롤 막대를 가리므로 가운데 일부만 남긴다.
        return min(MAX_LENGTH, self.height() if self.orientation() == "vertical" else self.width())

    def _detect_edge_from_position(self) -> str:
        screen = self._current_screen()
        if screen is None:
            return self._edge
        avail = screen.availableGeometry()
        cx = self.x() + self.width() // 2
        cy = self.y() + self.height() // 2
        distances = {
            "left": cx - avail.x(),
            "right": (avail.x() + avail.width()) - cx,
            "top": cy - avail.y(),
            "bottom": (avail.y() + avail.height()) - cy,
        }
        return min(distances, key=distances.get)

    def _snap_to_nearest_edge(self) -> None:
        if self._mode != self.MODE_PINNED:
            return
        new_edge = self._detect_edge_from_position()
        old_orientation = self.orientation()
        self._edge = new_edge
        new_orientation = self.orientation()

        if new_orientation != old_orientation:
            self._build_ui()
            self.move(self._pinned_pos(center=True))
        elif self._refit():
            self.move(self._pinned_pos())
        else:
            target = self._pinned_pos()
            self._snap_anim.stop()
            self._snap_anim.setStartValue(self.pos())
            self._snap_anim.setEndValue(target)
            self._snap_anim.start()
        self._update_tuck_button()
        self.state_changed.emit()

    def edge(self) -> str:
        return self._edge

    def toggle_orientation(self) -> None:
        if self._mode == self.MODE_TUCKED:
            return
        if self._mode == self.MODE_PEEKED:
            self._enter_pinned(animated=False)
        new_edge = "top" if self.orientation() == "vertical" else "right"
        old_orientation = self.orientation()
        self._edge = new_edge
        if self.orientation() != old_orientation:
            self._build_ui()
            self.move(self._pinned_pos(center=True))
        else:
            self.move(self._pinned_pos())
        self.show()
        self.raise_()
        self._update_tuck_button()
        self.state_changed.emit()

    def _enter_pinned(self, animated: bool) -> None:
        previous = self._mode
        self._mode = self.MODE_PINNED
        self._cursor_timer.stop()
        self._leave_timer.stop()
        self._strip.hide_animated()
        self.move(self._pinned_pos())
        if animated and previous == self.MODE_TUCKED:
            self._fade_in_dock()
        else:
            self.setWindowOpacity(1.0)
            if not self.isVisible():
                self.show()
            self.raise_()
        self._update_tuck_button()

    def _enter_tucked(self, animated: bool) -> None:
        if self._mode == self.MODE_TUCKED:
            return
        previous = self._mode
        self._mode = self.MODE_TUCKED
        self._leave_timer.stop()
        self._hover_label.hide_immediate()
        self._hovered_button = None
        strip_pos = self._strip_origin()
        self._strip.show_at(
            strip_pos.x(), strip_pos.y(), self._strip_cross_length(), edge=self._edge
        )
        if animated:
            self._fade_out_dock_then_hide()
        else:
            self.hide()
        self._update_tuck_button()
        if previous == self.MODE_PINNED:
            self.tucked.emit()

    def _enter_peeked(self) -> None:
        if self._mode != self.MODE_TUCKED:
            return
        self._mode = self.MODE_PEEKED
        self._strip.hide_animated()
        self.move(self._pinned_pos())
        self._fade_in_dock()
        self._update_tuck_button()
        self._cursor_timer.start()

    def _fade_in_dock(self) -> None:
        self._fade_anim.stop()
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
            self.raise_()
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()

    def _fade_out_dock_then_hide(self) -> None:
        if not self.isVisible():
            return
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self._after_fade_out, Qt.SingleShotConnection)
        self._fade_anim.start()

    def _after_fade_out(self) -> None:
        if self._mode == self.MODE_TUCKED:
            self.hide()

    def _on_strip_hover(self) -> None:
        if self._mode == self.MODE_TUCKED:
            self._enter_peeked()

    def _poll_cursor(self) -> None:
        if self._mode != self.MODE_PEEKED:
            return
        if self._auto_tuck_paused:
            self._leave_timer.stop()
            return
        if not self.isVisible():
            return
        cur = QCursor.pos()
        buf = self.geometry().adjusted(
            -self.PEEK_BUFFER_PX,
            -self.PEEK_BUFFER_PX,
            self.PEEK_BUFFER_PX,
            self.PEEK_BUFFER_PX,
        )
        if buf.contains(cur):
            self._leave_timer.stop()
        elif not self._leave_timer.isActive():
            self._leave_timer.start()

    def _on_peek_leave(self) -> None:
        if self._mode == self.MODE_PEEKED:
            self._cursor_timer.stop()
            self._enter_tucked(animated=True)

    def _update_tuck_button(self) -> None:
        if self._mode == self.MODE_PINNED:
            icon_map = {
                "left": "chevron_left",
                "right": "chevron_right",
                "top": "chevron_up",
                "bottom": "chevron_down",
            }
            tip = "가장자리에 숨기기"
        else:
            icon_map = {
                "left": "chevron_right",
                "right": "chevron_left",
                "top": "chevron_down",
                "bottom": "chevron_up",
            }
            tip = "도크 고정하기"
        icon_name = icon_map.get(self._edge, "chevron_right")
        self._tuck_btn.setIcon(make_icon(icon_name, size=18, color=COLORS["mute"]))
        self._tuck_btn.setToolTip(tip)
        self._tuck_btn.setAccessibleName(tip)

    def hideEvent(self, event) -> None:
        self._cursor_timer.stop()
        self._leave_timer.stop()
        self._label_hide_timer.stop()
        self._hover_label.hide_immediate()
        self._hovered_button = None
        super().hideEvent(event)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if self._hovered_button is not None:
            btn = self._hovered_button
            anchor, side = self._hover_anchor_for(btn)
            self._hover_label.show_for(
                btn.item.name,
                btn.item.description,
                anchor,
                side=side,
            )

    def _on_button_hover_in(self, btn: IconButton) -> None:
        if self._mode == self.MODE_TUCKED:
            return
        self._label_hide_timer.stop()
        self._hovered_button = btn
        anchor, side = self._hover_anchor_for(btn)
        self._hover_label.show_for(
            btn.item.name,
            btn.item.description,
            anchor,
            side=side,
        )

    def _hover_anchor_for(self, btn: IconButton):
        if self._edge == "left":
            return btn.mapToGlobal(QPoint(btn.width(), btn.height() // 2)), "right"
        if self._edge == "right":
            return btn.mapToGlobal(QPoint(0, btn.height() // 2)), "left"
        if self._edge == "top":
            return btn.mapToGlobal(QPoint(btn.width() // 2, btn.height())), "below"
        return btn.mapToGlobal(QPoint(btn.width() // 2, 0)), "above"

    def _on_button_hover_out(self, btn: IconButton) -> None:
        if self._hovered_button is btn:
            self._hovered_button = None
        self._label_hide_timer.start()

    def _maybe_hide_label(self) -> None:
        if self._hovered_button is None:
            self._hover_label.hide_animated()

    def _show_handle_menu(self, global_pos: QPoint) -> None:
        menu = ui.Menu(self)

        if self._mode == self.MODE_PINNED:
            act_tuck = menu.addAction("가장자리에 숨기기")
            act_tuck.triggered.connect(self.toggle_tuck)
        else:
            act_pin = menu.addAction("도크 고정하기")
            act_pin.triggered.connect(self.toggle_tuck)

        act_hide = menu.addAction("도크 닫기  (트레이에서 다시 열기)")
        act_hide.triggered.connect(self.hide_requested.emit)

        menu.addSeparator()

        act_open_dir = menu.addAction("캡처 저장 폴더 열기")
        act_open_dir.triggered.connect(self.open_captures_dir)

        act_change_dir = menu.addAction("캡처 저장 경로 변경…")
        act_change_dir.triggered.connect(lambda: self.change_captures_dir())

        act_settings = menu.addAction("설정…")
        act_settings.triggered.connect(lambda: self.item_clicked.emit("settings"))

        act_hotkeys = menu.addAction("단축키 설정…")
        act_hotkeys.triggered.connect(self.hotkey_settings_requested.emit)

        try:
            from .system_integration import get_prtsc_routes_to_snipping
            routes = get_prtsc_routes_to_snipping()
        except Exception:
            routes = None
        if routes is True:
            act_prtsc = menu.addAction("PrtSc로 부분 캡처 (Windows 설정 변경)")
            act_prtsc.triggered.connect(self.prtsc_takeover_requested.emit)
        elif routes is False:
            act_prtsc = menu.addAction("PrtSc를 Windows 기본으로 되돌리기")
            act_prtsc.triggered.connect(self.prtsc_release_requested.emit)

        menu.addSeparator()

        act_update = menu.addAction("업데이트 설정…")
        act_update.triggered.connect(self.update_settings_requested.emit)

        act_about = menu.addAction("정보 / 진단…")
        act_about.triggered.connect(self.about_requested.emit)

        act_quit = menu.addAction(f"{APP_NAME} 종료")
        act_quit.triggered.connect(self.quit_requested.emit)

        menu.exec(global_pos)

    def open_captures_dir(self) -> None:
        try:
            path = get_captures_dir()
        except OSError:
            Toast.show_text("저장 폴더를 만들 수 없습니다", duration_ms=2400)
            return
        try:
            os.startfile(str(path))
        except Exception:
            try:
                subprocess.Popen(["explorer", str(path)])
            except Exception:
                Toast.show_text("폴더를 열 수 없습니다", duration_ms=1500)

    def change_captures_dir(self, parent: QWidget | None = None) -> None:
        try:
            current = str(get_captures_dir())
        except OSError:
            current = ""
        chosen = QFileDialog.getExistingDirectory(
            parent or self,
            "캡처 저장 폴더 선택",
            current,
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks,
        )
        if not chosen:
            return
        try:
            ok = set_captures_dir(chosen)
        except OSError:
            Toast.show_text("저장 경로를 저장하지 못했습니다", duration_ms=2400)
            return
        if ok:
            Toast.show_text(f"저장 폴더를 바꿨습니다\n{chosen}", duration_ms=2000, done=True)
        else:
            Toast.show_text("이 폴더에는 저장할 수 없습니다", duration_ms=1500)
