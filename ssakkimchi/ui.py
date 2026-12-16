"""화면 공통 부품: 글꼴, 단추, 스위치, 창 틀, 메뉴, 초점선.

색과 치수는 tokens.py에 있고, 여기서는 그 값을 Qt 부품에 입힌다.
떠 있는 창은 그림자를 쓰지 않는다. 그림자가 차지하는 투명한 여백이 아래 창의 클릭을 막기 때문이다."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QApplication, QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QKeySequenceEdit,
    QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QToolButton, QVBoxLayout, QWidget,
)

from .capture_exclude import exclude_from_capture
from .icons import app_icon, make_icon
from .tokens import APP_NAME, COLORS, RADIUS

_FALLBACK_FAMILY = "Malgun Gothic"
_family: str | None = None
_RING_ROOM = 5  # 초점선 3px + 바깥 여백 2px


def asset_path(*parts: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return root.joinpath("assets", *parts)


def family() -> str:
    """앱에 든 글꼴을 한 번만 등록한다. 시스템에는 설치하지 않는다."""
    global _family
    if _family is None:
        found = QFontDatabase.applicationFontFamilies(
            QFontDatabase.addApplicationFont(str(asset_path("fonts", "PretendardVariable.ttf"))))
        _family = found[0] if found else _FALLBACK_FAMILY
    return _family


def font(px: int, weight: int = 560) -> QFont:
    f = QFont(family())
    f.setPixelSize(px)
    if family() == _FALLBACK_FAMILY:
        f.setWeight(QFont.Bold if weight >= 700 else QFont.Normal)
    else:
        f.setVariableAxis(QFont.Tag("wght"), weight)
    f.setLetterSpacing(QFont.PercentageSpacing, 97)
    return f


def label(text: str = "", px: int = 15, weight: int = 560, color: str = "ink", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setFont(font(px, weight))
    w.setStyleSheet(f"color: {COLORS[color]}; background: transparent;")
    w.setWordWrap(wrap)
    return w


_BUTTON_COLORS = {  # 바탕, 글자, 올렸을 때, 테두리
    "black": ("ink", "on_ink", "ink_hover", None),
    "soft": ("soft", "ink", "soft_hover", None),
    "line": ("clear", "ink", "wash", "line_strong"),
    "bare": ("clear", "ink", "wash", None),
}


def dress(button: QPushButton, kind: str = "soft", height: int = 36, icon: str = "", px: int = 15) -> QPushButton:
    """단추 하나에 모양을 입힌다. 동작과 글자는 그대로 둔다."""
    bg, fg, hover, border = _BUTTON_COLORS[kind]
    pad = 0 if kind == "bare" else 17
    over = f"color: {COLORS['success']};" if kind == "bare" else f"background: {COLORS[hover]};"
    edge = f"1px solid {COLORS[border]}" if border else "none"
    button.setFont(font(px, 710))
    button.setFixedHeight(height)
    button.setCursor(Qt.PointingHandCursor)
    button.setStyleSheet(
        f"QPushButton {{ background: {COLORS[bg]}; color: {COLORS[fg]}; border: {edge};"
        f" border-radius: {height // 2}px; padding: 0 {pad}px; min-width: 32px; outline: none; }}"
        f"QPushButton:hover {{ {over} }}"
        f"QPushButton:pressed {{ padding-top: 2px; }}"
        f"QPushButton:disabled {{ color: {COLORS['disabled']}; background: {COLORS['clear' if border else 'soft']}; }}")
    if icon:
        # Qt는 아이콘과 글자를 4px만 띄우므로 글자 쪽에 3px를 더 둔다.
        side = "left" if icon == "arrow" else "right"
        button.setIcon(make_icon(icon, size=20, color=COLORS[fg], gap=3, gap_side=side))
        button.setIconSize(QSize(23, 20))
    return button


def button(text: str, kind: str = "soft", height: int = 36, icon: str = "", px: int = 15) -> QPushButton:
    made = dress(QPushButton(text), kind, height, icon, px)
    made.setAutoDefault(False)
    return made


def icon_button(icon: str, name: str, size: int = 38, glyph: int = 18, parent: QWidget | None = None) -> QToolButton:
    made = QToolButton(parent)
    made.setFixedSize(size, size)
    made.setIcon(make_icon(icon, size=glyph, color=COLORS["ink"]))
    made.setIconSize(QSize(glyph, glyph))
    made.setAccessibleName(name)
    made.setToolTip(name)
    made.setCursor(Qt.PointingHandCursor)
    made.setFocusPolicy(Qt.StrongFocus)
    made.setStyleSheet(
        f"QToolButton {{ background: transparent; border: none; border-radius: {size // 2}px; }}"
        f"QToolButton:hover {{ background: {COLORS['wash']}; }}")
    return made


class ElidedLabel(QLabel):
    """폭이 모자라면 줄마다 가운데를 줄인다(확장자는 남는다). 전체 글은 도움말로 보인다."""

    def __init__(self, text: str = "", px: int = 14, weight: int = 560, color: str = "mute") -> None:
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setFont(font(px, weight))
        self._color = QColor(COLORS[color])
        self.setText(text)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)
        self.updateGeometry()

    def _lines(self) -> list[str]:
        return self.text().split("\n")

    def sizeHint(self) -> QSize:
        m = self.fontMetrics()
        return QSize(max(m.horizontalAdvance(t) for t in self._lines()) + 4, m.lineSpacing() * len(self._lines()) + 2)

    def minimumSizeHint(self) -> QSize:
        return QSize(60, self.sizeHint().height())

    def shown_text(self) -> str:
        m = self.fontMetrics()
        return "\n".join(m.elidedText(t, Qt.ElideMiddle, self.width()) for t in self._lines())

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setPen(self._color)
        p.setFont(self.font())
        p.drawText(self.rect(), int(self.alignment() | Qt.AlignVCenter), self.shown_text())


class Switch(QCheckBox):
    """글은 왼쪽, 스위치는 오른쪽. 줄 전체를 누를 수 있다."""

    TRACK = QSize(44, 25)

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setFont(font(15, 560))
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(36)

    def hitButton(self, pos: QPoint) -> bool:
        return self.rect().contains(pos)

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + self.TRACK.width() + 24, 36)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setFont(self.font())
        p.setPen(QColor(COLORS["ink"]))
        p.drawText(self.rect(), int(Qt.AlignLeft | Qt.AlignVCenter), self.text())
        track = QRectF(self.width() - self.TRACK.width(), (self.height() - self.TRACK.height()) / 2,
                       self.TRACK.width(), self.TRACK.height())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(COLORS["ink" if self.isChecked() else "switch_off"]))
        p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        x = track.right() - 21 if self.isChecked() else track.left() + 4
        p.setBrush(QColor(COLORS["on_ink"]))
        p.drawEllipse(QRectF(x, track.center().y() - 8.5, 17, 17))


class Art(QWidget):
    """투명한 바탕의 그림 하나. 화면 배율에 맞춰 줄여 그린다."""

    def __init__(self, name: str, width: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source = QPixmap(str(asset_path("brand", name)))
        ratio = self._source.height() / self._source.width() if self._source.width() else 1
        self.setFixedSize(width, round(width * ratio))
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def paintEvent(self, _event) -> None:
        if self._source.isNull():
            return
        ratio = self.devicePixelRatioF()
        shown = self._source.scaled(self.size() * ratio, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        shown.setDevicePixelRatio(ratio)
        QPainter(self).drawPixmap(0, 0, shown)


def paint_panel(widget: QWidget, color: str, radius: float, border: str | None = "line") -> None:
    """모서리 바깥은 완전히 투명하게 남겨 클릭이 아래 창으로 지나가게 한다."""
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(QColor(COLORS[border]), 1) if border else Qt.NoPen)
    p.setBrush(QColor(COLORS[color]))
    p.drawRoundedRect(QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


def paint_capsule(p: QPainter, text: str, center: QPoint, within: QRect, px: int = 15, dark: bool = True) -> QRect:
    """화면을 덮는 도구(영역 선택, 측정)에 쓰는 안내 글. within 밖으로 나가지 않게 놓는다."""
    f = font(px, 710)
    size = QFontMetrics(f).size(Qt.TextSingleLine, text) + QSize(32, 18)
    box = QRect(QPoint(0, 0), size)
    box.moveCenter(center)
    box.moveLeft(max(within.left() + 4, min(box.left(), within.right() - box.width() - 3)))
    box.moveTop(max(within.top() + 4, min(box.top(), within.bottom() - box.height() - 3)))
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(QColor(COLORS["line_on_ink" if dark else "line"]), 1))
    p.setBrush(QColor(COLORS["ink" if dark else "paper"]))
    p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
    p.setPen(QColor(COLORS["on_ink" if dark else "ink"]))
    p.setFont(f)
    p.drawText(box, Qt.AlignCenter, text)
    p.restore()
    return box


class _Sheet:
    """제목줄 없는 둥근 창. 빈 곳을 끌어 옮기고, 닫기 단추와 Esc로 닫는다."""

    _resizable = False

    def _init_sheet(self, resizable: bool = False) -> None:
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowIcon(app_icon())
        self._resizable = resizable
        self.setMouseTracking(resizable)
        self.close_button = icon_button("close", "닫기", parent=self)
        self.close_button.clicked.connect(self._close_clicked)

    def _close_clicked(self) -> None:
        self.reject()

    def _paint_sheet(self) -> None:
        paint_panel(self, "paper", RADIUS["dialog"])

    def paintEvent(self, _event) -> None:
        self._paint_sheet()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.close_button.move(self.width() - self.close_button.width() - 10, 10)
        self.close_button.raise_()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        exclude_from_capture(self)

    def _edges(self, pos: QPoint) -> Qt.Edges:
        edges = Qt.Edges()
        if self._resizable:
            if pos.x() < 8:
                edges |= Qt.LeftEdge
            elif pos.x() >= self.width() - 8:
                edges |= Qt.RightEdge
            if pos.y() < 8:
                edges |= Qt.TopEdge
            elif pos.y() >= self.height() - 8:
                edges |= Qt.BottomEdge
        return edges

    def mousePressEvent(self, event) -> None:
        handle = self.windowHandle()
        if event.button() != Qt.LeftButton or handle is None:
            return super().mousePressEvent(event)
        edges = self._edges(event.position().toPoint())
        if edges:
            handle.startSystemResize(edges)
        else:
            handle.startSystemMove()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        edges = self._edges(event.position().toPoint())
        diagonal = {Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor, Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
                    Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor, Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor}
        if edges in diagonal:
            self.setCursor(diagonal[edges])
        elif edges & (Qt.LeftEdge | Qt.RightEdge):
            self.setCursor(Qt.SizeHorCursor)
        elif edges & (Qt.TopEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)


class Dialog(_Sheet, QDialog):
    """앱 아이콘과 제목이 있는 기본 창. 내용은 self.body에 넣는다."""

    def __init__(self, title: str, resizable: bool = False, header: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._init_sheet(resizable)
        self.setWindowTitle(title)
        outer = QVBoxLayout(self)
        outer.setSpacing(0)
        if header:
            outer.setContentsMargins(24, 14, 24, 22)
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 40, 12)
            row.setSpacing(10)
            mark = QLabel()
            mark.setPixmap(app_icon().pixmap(QSize(26, 26), self.devicePixelRatioF()))
            mark.setFixedHeight(30)
            row.addWidget(mark)
            self.heading = label(title, 19, 840)
            row.addWidget(self.heading, 1)
            outer.addLayout(row)
        else:
            outer.setContentsMargins(0, 0, 0, 0)
        self.body = outer


class MessageBox(_Sheet, QMessageBox):
    """묻거나 알리는 창. QMessageBox의 단추 역할과 Esc 동작을 그대로 쓴다."""

    _HEADER = 58

    def __init__(self, title: str = "", heading: str = "", detail: str = "", parent=None) -> None:
        super().__init__(parent)
        self._init_sheet()
        self.setIcon(QMessageBox.NoIcon)
        self.setTextFormat(Qt.PlainText)
        self.setWindowTitle(title)
        self.setText(heading)
        self.setInformativeText(detail)

    def _close_clicked(self) -> None:
        self.close()  # Esc와 같은 단추가 눌린 것으로 처리된다

    def prepare(self) -> None:
        """단추를 모두 넣은 뒤 모양을 입힌다. 창을 띄울 때 저절로 불린다."""
        self.ensurePolished()
        for name, text_font, color in (("qt_msgbox_label", font(19, 840), "ink"),
                                       ("qt_msgbox_informativelabel", font(15, 560), "mute")):
            text = self.findChild(QLabel, name)
            if text is not None:
                # 여기에 QSS를 쓰면 Qt가 글꼴을 Windows 기본으로 되돌린다.
                text.setFont(text_font)
                shade = text.palette()
                shade.setColor(QPalette.WindowText, QColor(COLORS[color]))
                text.setPalette(shade)
                text.setMinimumWidth(400)
                text.setContentsMargins(0, 0, 0, 10 if color == "mute" else 4)
        for b in self.buttons():
            if isinstance(b, QPushButton):
                dress(b, "black" if self.buttonRole(b) == QMessageBox.AcceptRole else "soft", 44)
        box = self.findChild(QDialogButtonBox)
        if box is not None:
            box.setStyleSheet("QDialogButtonBox { button-layout: 3; }")  # 주요 단추를 오른쪽 끝에 둔다
        grid = self.layout()
        if grid is not None:
            grid.setContentsMargins(24, self._HEADER + 4, 24, 22)
            grid.setHorizontalSpacing(0)
            grid.setColumnStretch(1, 1)
            grid.setVerticalSpacing(8)
            for i in range(grid.count()):  # 아이콘이 있던 자리의 빈칸을 없앤다
                if grid.itemAt(i).spacerItem() is not None:
                    grid.itemAt(i).spacerItem().changeSize(0, 0)
            grid.invalidate()

    def showEvent(self, event) -> None:
        self.prepare()
        super().showEvent(event)

    def paintEvent(self, _event) -> None:
        self._paint_sheet()
        p = QPainter(self)
        p.drawPixmap(24, 16, app_icon().pixmap(QSize(26, 26), self.devicePixelRatioF()))
        p.setPen(QColor(COLORS["ink"]))
        p.setFont(font(15, 780))
        p.drawText(QRect(60, 16, self.width() - 120, 26), int(Qt.AlignLeft | Qt.AlignVCenter), self.windowTitle())


class Menu(QMenu):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFont(font(15, 560))
        self.setStyleSheet(
            f"QMenu {{ background: {COLORS['paper']}; color: {COLORS['ink']}; border: 1px solid {COLORS['line']};"
            f" border-radius: {RADIUS['menu']}px; padding: 8px; }}"
            f"QMenu::item {{ padding: 8px 16px 8px 14px; border-radius: 12px; }}"
            f"QMenu::item:selected {{ background: {COLORS['mint']}; }}"
            f"QMenu::separator {{ height: 1px; background: {COLORS['line']}; margin: 6px 12px; }}")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        exclude_from_capture(self)


class FocusRing(QWidget):
    """키보드로 옮긴 초점을 보여 준다. 마우스로 누른 단추에는 그리지 않는다."""

    _TEXT = (QLineEdit, QPlainTextEdit, QKeySequenceEdit, QAbstractSpinBox)

    def __init__(self) -> None:
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._target: QWidget | None = None
        self._keyboard = False
        self._gone = False
        self.hide()

    def on_focus_changed(self, old: QWidget | None, now: QWidget | None) -> None:
        if QApplication.mouseButtons() != Qt.NoButton:
            self._keyboard = False
        elif old is not None and now is not None and old.window() is now.window():
            self._keyboard = True
        self.follow(now if now is not None and (self._keyboard or isinstance(now, self._TEXT)) else None)

    def follow(self, target: QWidget | None) -> None:
        if self._target is not None:
            try:
                self._target.removeEventFilter(self)
            except RuntimeError:
                pass
        self._target = target if isinstance(target, (QAbstractButton, *self._TEXT)) or (
            target is not None and target.property("ring") is not None) else None
        if self._target is None:
            self.hide()
            # 창이 지워질 때 함께 지워지지 않게 부모에서 떼어 둔다.
            self.setParent(None)
            return
        self._target.installEventFilter(self)
        self.setParent(self._target.window())
        self._place()
        self.show()
        self.raise_()

    def _place(self) -> None:
        t = self._target
        spot = QRect(t.mapTo(t.window(), QPoint(0, 0)), t.size())
        self.setGeometry(spot.adjusted(-_RING_ROOM, -_RING_ROOM, _RING_ROOM, _RING_ROOM))

    def eventFilter(self, watched, event) -> bool:
        kind = event.type()
        if kind in (QEvent.Move, QEvent.Resize):
            self._place()
        elif kind in (QEvent.Hide, QEvent.Destroy):
            self.follow(None)
        return False

    def paintEvent(self, _event) -> None:
        t = self._target
        if t is None:
            return
        given = t.property("ring")
        radius = float(given) if given is not None else min(t.width(), t.height()) / 2
        dark = bool(t.window().property("darkSurface"))
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(COLORS["focus_on_ink" if dark else "focus"]), 3))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), radius + 3.5, radius + 3.5)


def install(app: QApplication) -> None:
    """앱 전체 모양. 기본 모양이 남는 부품(도움말, 스크롤 막대)까지 맞춘다."""
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)  # 어두운 Windows에서 글자와 바탕이 섞이지 않게
    app.setFont(font(15))
    palette = QPalette()
    for role, color in ((QPalette.Window, "paper"), (QPalette.Base, "field"), (QPalette.Button, "soft"),
                        (QPalette.WindowText, "ink"), (QPalette.Text, "ink"), (QPalette.ButtonText, "ink"),
                        (QPalette.Highlight, "mint"), (QPalette.HighlightedText, "ink"),
                        (QPalette.ToolTipBase, "ink"), (QPalette.ToolTipText, "on_ink"),
                        (QPalette.PlaceholderText, "mute")):
        palette.setColor(role, QColor(COLORS[color]))
    app.setPalette(palette)
    app.setStyleSheet(
        f"QToolTip {{ background: {COLORS['ink']}; color: {COLORS['on_ink']}; border: none; padding: 6px 9px; }}"
        "QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }"
        f"QScrollBar::handle:vertical {{ background: {COLORS['line_strong']}; border-radius: 4px; min-height: 32px; }}"
        "QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }"
        "QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }")
    for kind, px in (("QMessageBox", 15), ("QMenu", 15), ("QToolTip", 13)):
        app.setFont(font(px), kind)  # Windows가 따로 정해 둔 글꼴. 위 설정이 되돌리므로 마지막에 정한다
    app._ssak_focus_ring = ring = FocusRing()
    app.focusChanged.connect(ring.on_focus_changed)
