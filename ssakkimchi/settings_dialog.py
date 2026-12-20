"""설정 창. 저장 폴더, 단축키, PrtSc, 업데이트를 한곳에서 바꾼다.

저장과 네트워크 확인, 다른 창 열기는 호출한 쪽이 시그널을 받아서 한다."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from . import ui
from .paths import display_folder
from .tokens import APP_NAME, COLORS, RADIUS
from .update_check import UpdateAlertPrefs

WIDTH = 540
_SHORT_SCREEN = 720  # 이보다 낮은 화면에서는 큰 그림 면을 줄인다
PRTSC_TAKE = "Windows 설정 변경"
PRTSC_RELEASE = "Windows 기본으로 되돌리기"


class _Hero(QWidget):
    """앱 이름과 캐릭터가 있는 색 면. 화면이 낮으면 절반으로 줄인다."""

    def __init__(self, compact: bool) -> None:
        super().__init__()
        self.setFixedHeight(76 if compact else 125)
        art = ui.Art("character.png", 84 if compact else 148, self)
        art.move(WIDTH - 56 - art.width(), 4 if compact else 12)
        box = QVBoxLayout(self)
        box.setContentsMargins(26, 10 if compact else 27, 220, 8)
        box.setSpacing(2 if compact else 8)
        box.addWidget(ui.label(APP_NAME, 15, 760))
        box.addWidget(ui.label("설정", 22 if compact else 32, 840))
        box.addStretch(1)

    def paintEvent(self, _event) -> None:
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, 0)
        path = QPainterPath()
        path.addRoundedRect(r, RADIUS["hero"], RADIUS["hero"])
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillPath(path, QColor(COLORS["mint"]))


class SettingsDialog(ui.Dialog):
    auto_check_changed = Signal(bool)
    check_requested = Signal()
    alerts_reset_requested = Signal()
    folder_change_requested = Signal()
    folder_open_requested = Signal()
    hotkeys_requested = Signal()
    prtsc_takeover_requested = Signal()
    prtsc_release_requested = Signal()
    about_requested = Signal()
    guide_requested = Signal()

    def __init__(self, current: str, prefs: UpdateAlertPrefs, folder: Optional[Path] = None,
                 prtsc_to_windows: Optional[bool] = None, parent=None) -> None:
        super().__init__("설정", header=False, parent=parent)
        self.setFixedWidth(WIDTH)
        screen = QGuiApplication.primaryScreen()
        room = screen.availableGeometry().height() - 24 if screen is not None else 2000
        self.body.addWidget(_Hero(compact=room < _SHORT_SCREEN))

        content = QWidget()
        content.setObjectName("settingsContent")
        rows = QVBoxLayout(content)
        rows.setContentsMargins(24, 10, 24, 10)
        rows.setSpacing(0)

        self.folder_button = ui.button("", "bare", icon="folder")
        self.folder_button.setMaximumWidth(270)
        self.folder_button.clicked.connect(lambda: self.folder_change_requested.emit())
        self.folder_open_button = ui.button("열기", "line")
        self.folder_open_button.setAccessibleName("저장 폴더 열기")
        self.folder_open_button.clicked.connect(lambda: self.folder_open_requested.emit())
        rows.addWidget(self._row("저장 폴더", self.folder_button, self.folder_open_button))

        self.hotkeys_button = ui.button("단축키 설정", "bare", icon="arrow")
        self.hotkeys_button.setLayoutDirection(Qt.RightToLeft)  # 화살표를 글자 뒤에 둔다
        self.hotkeys_button.clicked.connect(lambda: self.hotkeys_requested.emit())
        rows.addWidget(self._row("단축키", self.hotkeys_button))

        self.prtsc_button = ui.button("", "line")
        self.prtsc_button.clicked.connect(self._on_prtsc)
        self._prtsc_row = self._row("PrtSc로 부분 캡처", self.prtsc_button)
        rows.addWidget(self._prtsc_row)

        rows.addSpacing(16)
        self.check_button = ui.button("지금 확인", "line", icon="retry")
        self.check_button.clicked.connect(lambda: self.check_requested.emit())
        head = QHBoxLayout()
        head.addWidget(ui.label("업데이트", 19, 840))
        head.addStretch(1)
        head.addWidget(self.check_button)
        rows.addLayout(head)

        # 지금 확인의 결과. 보이고 사라질 때 아래 줄이 움직이지 않게 자리를 늘 둔다.
        self.status = ui.label("", 14, 710, "ink", wrap=True)
        self.status.setMinimumHeight(20)
        rows.addWidget(self.status)
        self.auto_check = ui.Switch("시작할 때 확인")
        self.auto_check.setProperty("ring", 12)
        rows.addWidget(self.auto_check)
        rows.addWidget(ui.label(
            "꺼도 안전 확인을 위해 시작할 때 한 번 접속합니다. 이때는 사용 중지 안내만 보여 주고, "
            "새 버전은 알리지도 내려받지도 않습니다.", 13, 560, "mute", wrap=True))

        self.paused = ui.label("", 14, 560, "mute", wrap=True)
        self.reset_button = ui.button("미뤄 둔 알림 다시 받기", "line")
        self.reset_button.clicked.connect(lambda: self.alerts_reset_requested.emit())
        rows.addSpacing(8)
        rows.addWidget(self.paused)
        rows.addSpacing(6)
        rows.addWidget(self.reset_button, alignment=Qt.AlignLeft)

        rows.addSpacing(8)
        self.guide_button = ui.button("처음 안내", "line")
        self.guide_button.clicked.connect(lambda: self.guide_requested.emit())
        rows.addWidget(self.guide_button, alignment=Qt.AlignLeft)
        rows.addSpacing(10)
        self.about_button = ui.button("정보 / 진단", "bare")
        self.about_button.clicked.connect(lambda: self.about_requested.emit())
        foot = QHBoxLayout()
        foot.setSpacing(10)
        foot.addWidget(ui.label(f"지금 버전 {current}", 14, 560, "mute"))
        foot.addStretch(1)
        foot.addWidget(self.about_button)
        rows.addLayout(foot)

        # 낮은 화면에서는 색 면과 닫기 단추를 남기고 내용만 움직인다.
        self._content = content
        self._scroll = QScrollArea()
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFocusPolicy(Qt.NoFocus)
        self._scroll.setWidget(content)
        self._scroll.setStyleSheet("QScrollArea, QWidget#settingsContent { background: transparent; }")
        self._scroll.viewport().setAutoFillBackground(False)
        self.body.addWidget(self._scroll)
        self.body.addSpacing(RADIUS["dialog"] // 2)
        self._room = room

        self.show_folder(folder)
        self.show_prtsc(prtsc_to_windows)
        self.show_prefs(prefs)
        self.auto_check.toggled.connect(self.auto_check_changed)
        self.folder_button.setFocus()

    @staticmethod
    def _row(name: str, *controls: QWidget) -> QWidget:
        row = QWidget()
        row.setObjectName("settingsRow")
        row.setMinimumHeight(60)
        row.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        row.setStyleSheet(f"QWidget#settingsRow {{ border-bottom: 1px solid {COLORS['line']}; }}")
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 10, 0, 10)
        line.setSpacing(14)
        line.addWidget(ui.label(name, 16, 760))
        line.addStretch(1)
        for control in controls:
            line.addWidget(control)
        return row

    def _fit(self) -> None:
        """글이 늘거나 줄 때 창 높이를 맞춘다. 화면보다 크면 내용만 스크롤한다."""
        self._content.layout().activate()
        wanted = self._content.layout().totalHeightForWidth(WIDTH)
        around = self.body.itemAt(0).widget().height() + RADIUS["dialog"] // 2
        self._scroll.setFixedHeight(min(wanted, max(160, self._room - around)))
        self.setFixedHeight(self._scroll.height() + around)

    def _on_prtsc(self) -> None:
        if self.prtsc_button.text() == PRTSC_TAKE:
            self.prtsc_takeover_requested.emit()
        else:
            self.prtsc_release_requested.emit()

    def show_folder(self, folder: Optional[Path]) -> None:
        text = display_folder(folder) if folder is not None else "폴더를 열 수 없음"
        shown = self.folder_button.fontMetrics().elidedText(text, Qt.ElideMiddle, 200)
        self.folder_button.setText(shown)
        self.folder_button.setToolTip(str(folder or ""))
        self.folder_button.setAccessibleName(f"저장 폴더 바꾸기. 지금 {folder}" if folder else "저장 폴더 바꾸기")

    def show_prtsc(self, to_windows: Optional[bool]) -> None:
        """None이면 Windows 설정을 읽을 수 없다는 뜻이라 줄을 숨긴다."""
        self._prtsc_row.setVisible(to_windows is not None)
        self.prtsc_button.setText(PRTSC_TAKE if to_windows else PRTSC_RELEASE)
        self._fit()

    def show_prefs(self, prefs: UpdateAlertPrefs) -> None:
        self.auto_check.blockSignals(True)
        self.auto_check.setChecked(prefs.auto_check_enabled)
        self.auto_check.blockSignals(False)
        lines = []
        if prefs.is_snoozed():
            until = datetime.fromtimestamp(prefs.snooze_until)
            lines.append(f"{until.month}월 {until.day}일까지 새 버전 알림을 쉽니다.")
        if prefs.skipped_version:
            lines.append(f"{prefs.skipped_version} 버전은 건너뜁니다.")
        self.paused.setText("\n".join(lines))
        self.paused.setVisible(bool(lines))
        self.reset_button.setVisible(bool(lines))
        self._fit()

    def set_checking(self, checking: bool) -> None:
        self.check_button.setEnabled(not checking)
        self.check_button.setText("확인 중…" if checking else "지금 확인")
        if checking:
            self.show_status("")

    def show_status(self, text: str) -> None:
        self.status.setText(text)
        self._fit()
