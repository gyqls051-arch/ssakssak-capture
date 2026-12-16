from pathlib import Path
import sys

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .tokens import COLORS


_SVG_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{fill}" '
    'stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="{path}"/></svg>'
)

# 싹싹김치 공통 디자인 묶음의 24×24 선 아이콘
_ICONS = {
    "full": "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
    "region": "M7 2v15h15M2 7h15v15",
    "window": "M3 5h18v15H3ZM3 10h18",
    "scroll": "M5 3h14v18H5ZM12 7v10m-3-3 3 3 3-3",
    "record": "M3 6h12v12H3ZM15 10l6-3v10l-6-3",
    "gif": "M3 4h18v16H3ZM10 9l5 3-5 3Z",
    "color": "M4 20l4-1L20 7l-3-3L5 16ZM13 5l6 6",
    "distance": "M3 16 16 3l5 5L8 21ZM8 11l2 2m2-6 2 2",
    "ocr": "M5 9V5h14v4m-7-4v14m-4 0h8",
    "to_vertical": "M3 3h7v18H3ZM15 4l5 5-5 5M20 9h-7",
    "to_horizontal": "M3 3h18v7H3ZM4 15l5 5 5-5M9 20v-7",
    "gear": ("M10 2h4l.8 2.4 2.1 1.2 2.5-.4 2 3.5-1.7 2v2.6l1.7 2-2 3.5-2.5-.4-2.1 1.2L14 22h-4l-.8-2.4"
             "-2.1-1.2-2.5.4-2-3.5 1.7-2v-2.6l-1.7-2 2-3.5 2.5.4 2.1-1.2Z"
             "M15.5 12a3.5 3.5 0 1 1-7 0a3.5 3.5 0 1 1 7 0"),
    "stop": "M5 5h14v14H5Z",
    "close": "M5 5l14 14M5 19L19 5",
    "folder": "M2 7Q2 4 5 4h5l3 3h6q3 0 3 3v7q0 3-3 3H5q-3 0-3-3ZM2 10h20",
    "retry": "M3 4v6h6M3 10a9 9 0 1 1 1 7",
    "check": "M4 12l5 5L20 6",
    "arrow": "M4 12h16m-6-6 6 6-6 6",
    "download": "M12 2v13m-5-5 5 5 5-5M4 16v5h16v-5",
    "chevron_left": "M14 6l-6 6 6 6",
    "chevron_right": "M10 6l6 6-6 6",
    "chevron_up": "M6 14l6-6 6 6",
    "chevron_down": "M6 10l6 6 6-6",
}
_FILLED = {"stop"}
_SCALES = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)


def render_pixmap(name: str, size: int = 24, color: str = None) -> QPixmap:
    color = color or COLORS["ink"]
    svg = _SVG_TEMPLATE.format(color=color, fill=color if name in _FILLED else "none", path=_ICONS[name])
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter)
    painter.end()
    return pixmap


def make_icon(name: str, size: int = 24, color: str = None, gap: int = 0, gap_side: str = "right") -> QIcon:
    """화면 배율마다 또렷하도록 배율별 그림을 함께 넣는다. gap은 글자 쪽에 더 두는 빈칸."""
    icon = QIcon()
    for scale in _SCALES:
        glyph = render_pixmap(name, size=round(size * scale), color=color)
        if gap:
            wide = QPixmap(round((size + gap) * scale), glyph.height())
            wide.fill(Qt.transparent)
            p = QPainter(wide)
            p.drawPixmap(wide.width() - glyph.width() if gap_side == "left" else 0, 0, glyph)
            p.end()
            glyph = wide
        icon.addPixmap(glyph)
    return icon


def app_icon() -> QIcon:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    icon = QIcon(str(root / "assets" / "brand" / "app.ico"))
    # 아이콘 파일을 읽지 못해도 Qt 기본 아이콘이 나오지 않게 한다.
    return icon if not icon.isNull() else make_icon("record", size=64, color=COLORS["success"])
