"""업데이트 안내 창. 원인과 다음 행동을 보여 주고, 링크는 사용자가 누를 때만 연다."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from .update_check import _is_safe_http_url

OPEN_LABEL = "공식 릴리스 페이지 열기"
_NOTES_LIMIT = 300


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


def build_notice(result: dict) -> QMessageBox:
    """manual_update / install_error / killswitch 안내 창을 만든다."""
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
        detail += _notes(result)
    box = _box(title, heading, detail)
    box.setIcon(QMessageBox.Information if kind == "manual_update" else QMessageBox.Warning)
    url = result.get("manual_url")
    box.open_button = None
    if _is_safe_http_url(url):
        box.open_button = box.addButton(OPEN_LABEL, QMessageBox.AcceptRole)
        box.open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
    close = box.addButton(later, QMessageBox.RejectRole)
    box.setEscapeButton(close)
    box.setDefaultButton(box.open_button or close)
    return box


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
