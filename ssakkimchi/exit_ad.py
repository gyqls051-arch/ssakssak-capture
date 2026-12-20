"""앱 종료 시 뜨는 팝업 배너 다이얼로그.

기본값은 OFFCUT STUDIO 추천 배너입니다. 광고임을 알리는 "추천 도구 · AD" 표시는 항상 붙습니다.
배너를 바꾸려면 아래 ★배너 설정★ 블록만 고치면 됩니다 (코드 수정 불필요).

- assets/<BANNER_IMAGE> 이미지를 배너로 표시 (클릭 시 BANNER_URL 열림). 앱 파일에 들어 있어 인터넷이 없어도 보인다.
- 이미지를 읽을 수 없으면 BANNER_TITLE/SUBTITLE/DESC 로 글 배너 표시(fallback).
- BANNER_ENABLED = False 로 두면 종료 시 팝업이 아예 안 뜸.
- BANNER_URL = "" 로 두면 클릭/[방문] 버튼 없이 단순 안내 배너로 동작.
- 배너 그림과 링크는 앱에 구워 넣은 값만 쓴다. 인터넷에서 받아 바꾸지 않는다.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from . import ui
from .tokens import APP_NAME, COLORS


# ════════════════════════ ★배너 설정★ (여기만 고치면 됨) ════════════════════════
# 종료 시 팝업 배너를 띄울지. False면 조용히 종료.
BANNER_ENABLED = True

# 배너 이미지 (assets/ 폴더 기준). 다이얼로그 가로 448px에 맞춰 비율 그대로 줄인다.
# 원본: 싹싹김치 비디오 다운로더/web_ui/popup_exit.png (720×540)
BANNER_IMAGE = "promo/popup_exit.png"
BANNER_ALT = "광고: OFFCUT 사이트 열기"            # 화면 낭독기가 읽는 대체 텍스트

# 배너 또는 [방문] 버튼 클릭 시 열 주소. 빈 문자열("")이면 클릭/버튼 비활성.
# 앱에 구워 넣은 이 주소만 연다.
BANNER_URL = "https://www.offcut.dev/"

# ── 텍스트 카드(이미지 없을 때 fallback)용 문구 ──
BANNER_WINDOW_TITLE = "OFFCUT STUDIO"            # 창 제목
BANNER_TITLE = "OFFCUT STUDIO"                   # 큰 제목
BANNER_SUBTITLE = "Premiere Pro 컷편집 가속기"    # 부제
BANNER_DESC = (                                  # 설명 (\n 으로 줄바꿈)
    "자동 컷 · 자막 · AI 캡션 · 클립 라이브러리\n"
    "프리미어 프로로 편집하는 분께 추천합니다"
)
BANNER_BUTTON = "OFFCUT STUDIO 보러가기 →"        # 방문 버튼 문구
BANNER_ACCENT = "#19181E"                         # 이미지가 없을 때 글 배너의 바탕색 (hex)
AD_BADGE = "추천 도구 · AD"                        # 항상 보이는 광고 표시
# ══════════════════════════════════════════════════════════════════════════════

AD_WIDTH = 448
_AROUND_IMAGE_PX = 150  # 창 제목 · AD 표시와 단추 줄이 차지하는 높이


def _asset_dir() -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


def _load_ad_image() -> QPixmap:
    """앱에 들어 있는 배너 이미지를 읽는다. 못 읽으면 빈 QPixmap."""
    path = _asset_dir() / BANNER_IMAGE
    if path.is_file():
        pix = QPixmap(str(path))
        if not pix.isNull():
            return pix
    return QPixmap()


def _fit(image: QSize, room: QSize) -> QSize:
    """비율을 지키면서 다이얼로그 폭과 화면 안에 들어가는 크기 (논리 px)."""
    limit = QSize(min(AD_WIDTH, room.width() - 56), room.height() - _AROUND_IMAGE_PX)
    return image.scaled(limit.expandedTo(QSize(160, 120)), Qt.KeepAspectRatio)


def _rounded(image: QPixmap, radius: float) -> QPixmap:
    out = QPixmap(image.size())
    out.fill(Qt.transparent)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(out.rect()), radius, radius)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setClipPath(clip)
    p.drawPixmap(0, 0, image)
    p.end()
    return out


class ExitAdDialog(ui.Dialog):
    def __init__(self, parent=None) -> None:
        super().__init__(APP_NAME, parent=parent)
        self.setWindowTitle(BANNER_WINDOW_TITLE)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setModal(True)
        self.body.setContentsMargins(20, 14, 20, 18)

        image = _load_ad_image()
        if image.isNull():
            self._build_text_section()
        else:
            self._build_image_section(image)
        self.body.addSpacing(14)
        self._build_button_row()
        self.body.setSizeConstraint(QVBoxLayout.SetFixedSize)

    def _build_image_section(self, image: QPixmap) -> None:
        screen = QGuiApplication.primaryScreen()
        size = _fit(image.size(), screen.availableGeometry().size())
        # 배율이 높은 화면에서도 흐리지 않게 실제 픽셀 수만큼 남기되, 원본보다 키우지는 않는다.
        pixels = min(image.width(), round(size.width() * screen.devicePixelRatio()))
        ratio = pixels / size.width()
        shown = _rounded(image.scaledToWidth(pixels, Qt.SmoothTransformation), 16 * ratio)
        shown.setDevicePixelRatio(ratio)
        label = QLabel()
        label.setObjectName("AdImage")
        label.setPixmap(shown)
        label.setFixedSize(size)
        label.setAccessibleName(BANNER_ALT)
        label.setToolTip(BANNER_ALT)
        if BANNER_URL:
            label.setCursor(Qt.PointingHandCursor)
            label.mousePressEvent = lambda _e: self._open_link()
        # 아주 작은 화면에서는 단추 줄이 이미지보다 넓을 수 있다.
        self.body.addWidget(label, alignment=Qt.AlignHCenter)

    def _build_text_section(self) -> None:
        card = QFrame()
        card.setObjectName("AdCard")
        card.setStyleSheet(
            f"QFrame#AdCard {{ background: {BANNER_ACCENT}; border-radius: 16px; }}")
        card.setFixedSize(AD_WIDTH, 220)
        if BANNER_URL:
            card.setCursor(Qt.PointingHandCursor)
            card.mousePressEvent = lambda _e: self._open_link()
        box = QVBoxLayout(card)
        box.setContentsMargins(28, 24, 28, 24)
        box.setSpacing(8)
        box.addStretch(1)
        for text, px, weight in ((BANNER_TITLE, 28, 840), (BANNER_SUBTITLE, 16, 710),
                                 (BANNER_DESC, 14, 560)):
            box.addWidget(ui.label(text, px, weight, "on_ink", wrap=True))
        box.addStretch(1)
        self.body.addWidget(card)

    def _build_button_row(self) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        badge = ui.label(AD_BADGE, 13, 710, "mute")
        badge.setObjectName("AdBadge")
        badge.setStyleSheet(
            f"color: {COLORS['mute']}; border: 1px solid {COLORS['input_line']}; border-radius: 6px; padding: 2px 6px;")
        row.addWidget(badge, alignment=Qt.AlignVCenter)
        row.addStretch(1)
        if BANNER_URL:
            visit = ui.button(BANNER_BUTTON, "line", 48)
            visit.clicked.connect(self._open_link)
            row.addWidget(visit)
        close = ui.button("닫기", "black", 48, px=18)
        close.setStyleSheet(close.styleSheet() + "QPushButton { padding: 0 40px; }")
        close.clicked.connect(self.accept)
        close.setDefault(True)
        row.addWidget(close)
        self.body.addLayout(row)
        close.setFocus()

    def _open_link(self) -> None:
        if BANNER_URL:
            QDesktopServices.openUrl(QUrl(BANNER_URL))
        self.accept()
