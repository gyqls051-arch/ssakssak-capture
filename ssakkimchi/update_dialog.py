"""업데이트 안내 창과 설정 창. 원인과 다음 행동을 보여 주고, 링크는 사용자가 누를 때만 연다."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
)

from .tokens import COLORS, FONT_FAMILY
from .update_check import SNOOZE_DAYS, UpdateAlertPrefs, _is_safe_http_url

OPEN_LABEL = "공식 릴리스 페이지 열기"
DOWNLOAD_LABEL = "업데이트 받기"
SNOOZE_LABEL = f"{SNOOZE_DAYS}일 동안 안 보기"
SKIP_LABEL = "이 버전 건너뛰기"
_NOTES_LIMIT = 600


def _box(title: str, heading: str, detail: str) -> QMessageBox:
    box = QMessageBox()
    box.setWindowTitle(title)
    box.setTextFormat(Qt.PlainText)
    box.setText(heading)
    box.setInformativeText(detail)
    box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    return box


def _notes(result: dict) -> str:
    notes = str(result.get("release_notes") or "").strip()
    return f"\n\n달라진 점\n{notes[:_NOTES_LIMIT]}" if notes else ""


def build_notice(result: dict, current: str = "") -> QMessageBox:
    """새 버전 / install_error / killswitch 안내 창을 만든다.

    누른 단추는 호출한 쪽이 download_button · snooze_button · skip_button과 비교한다.
    없는 단추는 None이다. 내려받기는 사용자가 '업데이트 받기'를 누를 때만 시작한다."""
    kind = result.get("kind")
    detail = str(result.get("message") or "원인을 확인할 수 없습니다. 잠시 후 다시 시도해 주세요.")
    if kind == "killswitch":
        title, heading, later = "사용 중지 안내", "이 버전은 사용을 멈춰 주세요", "닫기"
    elif kind == "install_error":
        title, heading, later = "업데이트 실패", "업데이트를 설치하지 못했습니다", "닫기"
    else:
        latest = str(result.get("latest") or "")
        title, later = "업데이트 안내", "나중에"
        heading = f"새 버전 v{latest}이 있습니다" if latest else "새 버전이 있습니다"
        if result.get("required"):
            heading += "\n지금 버전은 지원이 종료되었습니다"
        if current and latest:
            versions = f"지금 버전 {current} → 새 버전 {latest}"
            # new_version의 message는 제목과 같은 문장이라 되풀이하지 않는다.
            detail = versions if kind == "new_version" else f"{versions}\n\n{detail}"
        detail += _notes(result)
    box = _box(title, heading, detail)
    is_update = kind in ("new_version", "force_update", "manual_update")
    box.setIcon(QMessageBox.Information if is_update else QMessageBox.Warning)
    url = result.get("manual_url")
    box.open_button = box.download_button = box.snooze_button = box.skip_button = None
    if kind in ("new_version", "force_update"):
        box.download_button = box.addButton(DOWNLOAD_LABEL, QMessageBox.AcceptRole)
    elif _is_safe_http_url(url):
        box.open_button = box.addButton(OPEN_LABEL, QMessageBox.AcceptRole)
        box.open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
    if is_update and not result.get("required"):
        box.snooze_button = box.addButton(SNOOZE_LABEL, QMessageBox.ActionRole)
        if result.get("latest"):
            box.skip_button = box.addButton(SKIP_LABEL, QMessageBox.ActionRole)
    close = box.addButton(later, QMessageBox.RejectRole)
    box.setEscapeButton(close)
    box.setDefaultButton(box.open_button or close)
    return box


class UpdateSettingsDialog(QDialog):
    """시작 시 확인 켜기/끄기, 지금 확인, 미뤄 둔 알림 되돌리기.

    저장과 네트워크 확인은 호출한 쪽이 시그널을 받아서 한다."""

    auto_check_changed = Signal(bool)
    check_requested = Signal()
    alerts_reset_requested = Signal()

    def __init__(self, current: str, prefs: UpdateAlertPrefs, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("업데이트 설정")
        self.setMinimumWidth(400)
        self.setStyleSheet(
            f"QDialog {{ background: {COLORS['bg_primary']}; font-family: {FONT_FAMILY}; }}"
            f"QLabel, QCheckBox {{ color: {COLORS['text_primary']}; font-size: 13px; }}"
            f"QLabel#hint {{ color: {COLORS['text_secondary']}; font-size: 12px; }}"
            # 색을 정하지 않으면 Windows 다크 모드에서 흰 바탕에 흰 글자가 된다.
            f"QPushButton {{ background: {COLORS['bg_primary']}; color: {COLORS['text_primary']};"
            f" border: 1px solid {COLORS['border_solid']}; border-radius: 6px;"
            " padding: 6px 16px; font-size: 13px; }"
            f"QPushButton:hover {{ background: {COLORS['bg_secondary']}; }}"
            f"QPushButton:disabled {{ color: {COLORS['text_tertiary']}; }}"
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(10)

        outer.addWidget(self._label(f"지금 버전 {current}"))
        self.auto_check = QCheckBox("시작할 때 업데이트 확인")
        outer.addWidget(self.auto_check)
        outer.addWidget(self._label(
            "꺼도 안전 확인을 위해 시작할 때 한 번 접속합니다. 이때는 사용 중지 안내만 보여 주고, "
            "새 버전은 알리지도 내려받지도 않습니다.", "hint"))

        self.paused = self._label("", "hint")
        outer.addWidget(self.paused)
        self.reset_button = QPushButton("미뤄 둔 알림 다시 받기")
        self.reset_button.setAutoDefault(False)
        self.reset_button.clicked.connect(lambda: self.alerts_reset_requested.emit())
        outer.addWidget(self.reset_button, alignment=Qt.AlignLeft)

        self.status = self._label("")
        outer.addWidget(self.status)

        row = QHBoxLayout()
        self.check_button = QPushButton("지금 확인")
        self.check_button.setAutoDefault(False)
        self.check_button.clicked.connect(lambda: self.check_requested.emit())
        close = QPushButton("닫기")
        close.clicked.connect(self.accept)
        row.addWidget(self.check_button)
        row.addStretch(1)
        row.addWidget(close)
        outer.addLayout(row)

        self.show_prefs(prefs)
        self.auto_check.toggled.connect(self.auto_check_changed)

    @staticmethod
    def _label(text: str, name: str = "") -> QLabel:
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        return label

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

    def set_checking(self, checking: bool) -> None:
        self.check_button.setEnabled(not checking)
        self.check_button.setText("확인 중…" if checking else "지금 확인")
        if checking:
            self.status.setText("")


def build_install_confirm(result: dict) -> QMessageBox:
    """검증이 끝난 업데이트를 지금 설치할지 묻는 창."""
    box = _box("업데이트 준비 완료", "새 버전을 설치하고 다시 시작할까요?",
               "배포 파일의 서명과 내용을 확인했습니다. 설치하는 동안 앱이 잠시 종료됩니다." + _notes(result))
    box.setIcon(QMessageBox.Question)
    box.install_button = box.addButton("설치하고 다시 시작", QMessageBox.AcceptRole)
    later = box.addButton("나중에", QMessageBox.RejectRole)
    box.setEscapeButton(later)
    box.setDefaultButton(later)
    return box
