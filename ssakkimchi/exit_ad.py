"""앱 종료 시 뜨는 팝업 배너 다이얼로그.

기본값은 OFFCUT STUDIO 추천 배너입니다. 광고임을 알리는 "추천 도구 · AD" 표시는 항상 붙습니다.
배너를 바꾸려면 아래 ★배너 설정★ 블록만 고치면 됩니다 (코드 수정 불필요).

- assets/<BANNER_IMAGE> 이미지를 배너로 표시 (클릭 시 BANNER_URL 열림). 앱 파일에 들어 있어 인터넷이 없어도 보인다.
- 이미지를 읽을 수 없으면 BANNER_TITLE/SUBTITLE/DESC 로 텍스트 그라데이션 카드 표시(fallback).
- BANNER_ENABLED = False 로 두면 종료 시 팝업이 아예 안 뜸.
- BANNER_URL = "" 로 두면 클릭/[방문] 버튼 없이 단순 안내 배너로 동작.
"""
from __future__ import annotations

import atexit
import json
import re
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)


# ════════════════════════ ★배너 설정★ (여기만 고치면 됨) ════════════════════════
# 종료 시 팝업 배너를 띄울지. False면 조용히 종료.
BANNER_ENABLED = True

# 배너 이미지 (assets/ 폴더 기준). 다이얼로그 가로 520px에 맞춰 비율 그대로 줄인다.
# 원본: 싹싹김치 비디오 다운로더/web_ui/popup_exit.png (720×540)
BANNER_IMAGE = "promo/popup_exit.png"
BANNER_ALT = "광고: OFFCUT 사이트 열기"            # 화면 낭독기가 읽는 대체 텍스트

# 배너 또는 [방문] 버튼 클릭 시 열 주소. 빈 문자열("")이면 클릭/버튼 비활성.
# 원격 설정으로 바꿀 수 없다.
BANNER_URL = "https://www.offcut.dev/"

# ── 텍스트 카드(이미지 없을 때 fallback)용 문구 ──
BANNER_WINDOW_TITLE = "OFFCUT STUDIO"            # 창 제목
BANNER_TITLE = "OFFCUT STUDIO"                   # 큰 제목
BANNER_SUBTITLE = "Premiere Pro 컷편집 가속기"    # 부제
BANNER_DESC = (                                  # 설명 (\n 으로 줄바꿈)
    "자동 컷 · 자막 · AI 캡션 · 클립 라이브러리\n"
    "싹싹김치 캡처 사용자에게 추천드려요"
)
BANNER_BUTTON = "OFFCUT STUDIO 보러가기 →"        # 방문 버튼 문구
BANNER_ACCENT = "#4f46e5"                         # 버튼/포인트 색 (hex)
AD_BADGE = "추천 도구 · AD"                        # 항상 보이는 광고 표시
# ══════════════════════════════════════════════════════════════════════════════

# ── 원격 배너 오버라이드 ──
# https://www.ssakkimchi.com/promo.json 하나만 고치면 전 앱 배너가 바뀐다.
# 앱 시작 시 fetch_remote_banner() 를 호출해 두면, 종료 팝업이 뜰 때
# 원격 설정이 내장 기본값을 덮어쓴다 (네트워크 실패 시 기본값 사용).
# 자동 업데이트 확인을 끈 사용자에게는 요청하지 않고 앱에 든 배너만 쓴다.
PROMO_URL = "https://www.ssakkimchi.com/promo.json"
_PROMO_TIMEOUT = 3.0
_PROMO_MAX_BYTES = 20_000
_IMAGE_MAX_BYTES = 5 * 1024 * 1024
_IMAGE_HOSTS = ("ssakkimchi.com", "www.ssakkimchi.com")

_remote_banner: dict = {}
_remote_image_path: Optional[Path] = None
_promo_started = False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Banner image redirect refused")


def _fetch_remote_image(url: object) -> None:
    """허용한 호스트의 HTTPS 이미지만 받는다. 이동 응답·큰 파일·오류면 이미지 없이 표시한다."""
    global _remote_image_path
    try:
        if not _is_safe_url(url, _IMAGE_HOSTS):
            return
        req = urllib.request.Request(url, headers={"User-Agent": "ssakssak-capture"})
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=_PROMO_TIMEOUT) as resp:
            img = resp.read(_IMAGE_MAX_BYTES + 1)
        if len(img) > _IMAGE_MAX_BYTES:
            return
        suffix = Path(urlparse(url).path).suffix.lower()
        if suffix not in (".png", ".jpg", ".jpeg", ".webp"):
            suffix = ".png"
        with tempfile.NamedTemporaryFile(prefix="ssak_exit_ad_", suffix=suffix, delete=False) as handle:
            handle.write(img)
            tmp = Path(handle.name)
        atexit.register(lambda: tmp.unlink(missing_ok=True))
        _remote_image_path = tmp
    except Exception:
        return


def fetch_remote_banner(app_key: str = "") -> None:
    """백그라운드에서 promo.json을 읽어 _remote_banner에 채운다.

    실패해도 조용히 넘어간다 (오프라인이면 내장 기본값으로 표시).
    """
    global _promo_started
    if _promo_started:
        return
    _promo_started = True

    def _run() -> None:
        global _remote_banner
        try:
            req = urllib.request.Request(
                PROMO_URL, headers={"User-Agent": "ssakssak-capture"})
            with urllib.request.urlopen(req, timeout=_PROMO_TIMEOUT) as resp:
                raw = resp.read(_PROMO_MAX_BYTES + 1)
            if len(raw) > _PROMO_MAX_BYTES:
                return
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                return
            # apps.<app_key> 가 있으면 banner 전체를 그쪽으로 덮어쓴다
            apps = data.get("apps") or {}
            banner = apps.get(app_key) or data.get("banner") or {}
            if isinstance(banner, dict) and banner:
                _remote_banner = banner
                _fetch_remote_image(banner.get("image"))
        except Exception:
            return

    threading.Thread(target=_run, name="promo-fetch", daemon=True).start()


def forget_remote_banner() -> None:
    """받아 둔 원격 배너를 버리고 앱에 든 것만 쓴다."""
    global _remote_banner, _remote_image_path
    _remote_banner, _remote_image_path = {}, None


# 원격 문구가 두 브랜드의 소유 관계를 드러내면 쓰지 않는다.
_OWNERSHIP = re.compile(
    r"자매|형제|계열|패밀리|자회사|모회사|본사|운영사|같은\s*(?:회사|팀|개발|제작)|만든\s*(?:곳|팀|회사)"
    r"|sister|sibling|family|parent\s+company|subsidiary|affiliate", re.IGNORECASE)
_TEXT_KEYS = ("title", "desc", "button")


def _is_safe_url(url: object, hosts: tuple[str, ...]) -> bool:
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 for c in url) or "\\" in url:
        return False
    try:
        p = urlparse(url)
        return (p.scheme == "https" and p.hostname in hosts
                and p.username is None and p.password is None and p.port in (None, 443))
    except ValueError:
        return False


def _cfg(key: str, default):
    """원격 promo.json 값이 올바르면 그것을, 없거나 잘못됐으면 내장 기본값을 반환."""
    v = _remote_banner.get(key)
    if key == "enabled":
        return v if isinstance(v, bool) else default
    if not isinstance(v, str) or not v.strip():
        return default
    if key == "accent" and not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        return default
    if key in _TEXT_KEYS and _OWNERSHIP.search(v):
        return default
    return v


AD_WIDTH = 520
_AROUND_IMAGE_PX = 150  # 창 제목 · AD 표시 · 단추 줄이 차지하는 높이


def _shade(hex_color: str, factor: float) -> str:
    """hex 색을 factor(<1 어둡게)만큼 조정. 버튼 hover/pressed 색 자동 생성용."""
    try:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        r, g, b = (max(0, min(255, int(c * factor))) for c in (r, g, b))
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return hex_color


def _asset_dir() -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


def _load_ad_image() -> QPixmap:
    """원격 이미지 → 앱에 든 이미지 순서로 읽는다. 둘 다 못 읽으면 빈 QPixmap."""
    for path in (_remote_image_path, _asset_dir() / BANNER_IMAGE):
        if path is not None and path.is_file():
            pix = QPixmap(str(path))
            if not pix.isNull():
                return pix
    return QPixmap()


def _fit(image: QSize, room: QSize) -> QSize:
    """비율을 지키면서 다이얼로그 폭과 화면 안에 들어가는 크기 (논리 px)."""
    limit = QSize(min(AD_WIDTH, room.width() - 32), room.height() - _AROUND_IMAGE_PX)
    return image.scaled(limit.expandedTo(QSize(160, 120)), Qt.KeepAspectRatio)


class ExitAdDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(_cfg('title', BANNER_WINDOW_TITLE))
        self.setWindowFlags(
            Qt.Dialog | Qt.WindowStaysOnTopHint | Qt.WindowCloseButtonHint
        )
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        badge = QLabel(AD_BADGE)
        badge.setObjectName("AdBadge")
        badge.setStyleSheet("background: #ffffff; color: #4a5568; padding: 8px 16px; font-size: 12px;")
        root.addWidget(badge)

        image = _load_ad_image()
        if image.isNull():
            self.setFixedWidth(AD_WIDTH)
            self._build_text_section(root)
        else:
            self._build_image_section(root, image)

        self._build_button_row(root)

    def _build_image_section(self, root: QVBoxLayout, image: QPixmap) -> None:
        screen = QGuiApplication.primaryScreen()
        size = _fit(image.size(), screen.availableGeometry().size())
        # 배율이 높은 화면에서도 흐리지 않게 실제 픽셀 수만큼 남기되, 원본보다 키우지는 않는다.
        pixels = min(image.width(), round(size.width() * screen.devicePixelRatio()))
        shown = image.scaledToWidth(pixels, Qt.SmoothTransformation)
        shown.setDevicePixelRatio(pixels / size.width())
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
        root.addWidget(label, alignment=Qt.AlignHCenter)
        root.setSizeConstraint(QVBoxLayout.SetFixedSize)

    def _build_text_section(self, root: QVBoxLayout) -> None:
        card = QFrame()
        card.setObjectName("AdCard")
        card.setStyleSheet(
            """
            QFrame#AdCard {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #1a1a2e, stop:0.5 #16213e, stop:1 #0f3460);
            }
            """
        )
        card.setFixedHeight(280)
        if BANNER_URL:
            card.setCursor(Qt.PointingHandCursor)
            card.mousePressEvent = lambda _e: self._open_link()

        cl = QVBoxLayout(card)
        cl.setAlignment(Qt.AlignCenter)
        cl.setContentsMargins(40, 32, 40, 32)
        cl.setSpacing(0)

        brand = QLabel(_cfg('title', BANNER_TITLE))
        bf = QFont()
        bf.setPointSize(30)
        bf.setBold(True)
        bf.setLetterSpacing(QFont.AbsoluteSpacing, 2)
        brand.setFont(bf)
        brand.setAlignment(Qt.AlignCenter)
        brand.setStyleSheet("color: #ffffff;")

        tagline = QLabel(BANNER_SUBTITLE)  # 원격 subtitle은 쓰지 않는다. 광고 표시는 AD_BADGE가 맡는다.
        tf = QFont()
        tf.setPointSize(13)
        tagline.setFont(tf)
        tagline.setAlignment(Qt.AlignCenter)
        tagline.setStyleSheet("color: #a5b4fc; margin-top: 6px;")

        desc = QLabel(_cfg('desc', BANNER_DESC))
        desc.setAlignment(Qt.AlignCenter)
        desc.setStyleSheet("color: #cbd5e0; margin-top: 18px; line-height: 1.6;")

        for label in (brand, tagline, desc):
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)

        cl.addWidget(brand)
        cl.addSpacing(6)
        cl.addWidget(tagline)
        cl.addSpacing(16)
        cl.addWidget(desc)

        root.addWidget(card)

    def _build_button_row(self, root: QVBoxLayout) -> None:
        row = QFrame()
        row.setStyleSheet("background: #ffffff;")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(16, 14, 16, 14)
        rl.setSpacing(8)

        close_btn = QPushButton("닫기")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(
            """
            QPushButton {
                background: #e2e8f0; color: #2d3748;
                border: none; padding: 10px 20px;
                border-radius: 6px; font-size: 13px;
            }
            QPushButton:hover { background: #cbd5e0; }
            """
        )
        close_btn.clicked.connect(self.accept)
        close_btn.setDefault(True)
        close_btn.setFocus()

        rl.addStretch()
        rl.addWidget(close_btn)

        if BANNER_URL:
            visit_btn = QPushButton(_cfg('button', BANNER_BUTTON))
            visit_btn.setCursor(Qt.PointingHandCursor)
            visit_btn.setAutoDefault(False)
            visit_btn.setStyleSheet(
                f"""
                QPushButton {{
                    background: {_cfg('accent', BANNER_ACCENT)}; color: white;
                    border: none; padding: 10px 20px;
                    border-radius: 6px; font-size: 13px; font-weight: bold;
                }}
                QPushButton:hover {{ background: {_shade(_cfg('accent', BANNER_ACCENT), 0.85)}; }}
                QPushButton:pressed {{ background: {_shade(_cfg('accent', BANNER_ACCENT), 0.7)}; }}
                """
            )
            visit_btn.clicked.connect(self._open_link)
            rl.addWidget(visit_btn)

        root.addWidget(row)

    def _open_link(self) -> None:
        if BANNER_URL:
            QDesktopServices.openUrl(QUrl(BANNER_URL))
        self.accept()
