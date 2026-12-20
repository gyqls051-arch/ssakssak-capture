"""업데이트 안내 창. 원인과 다음 행동을 보여 주고, 링크는 사용자가 누를 때만 연다."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from . import ui
from .update_check import SNOOZE_DAYS, _is_safe_http_url

OPEN_LABEL = "공식 릴리스 페이지 열기"
UPDATE_LABEL = "지금 업데이트"
DOWNLOAD_LABEL = UPDATE_LABEL
SNOOZE_LABEL = f"{SNOOZE_DAYS}일 동안 안 보기"
SKIP_LABEL = "이 버전 건너뛰기"
RESUME_LABEL = "다시 설치하기"
_NOTES_LIMIT = 600


def _box(title: str, heading: str, detail: str) -> ui.MessageBox:
    box = ui.MessageBox(title, heading, detail)
    box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    return box


def _notes(result: dict) -> str:
    notes = str(result.get("release_notes") or "").strip()
    return f"\n\n달라진 점\n{notes[:_NOTES_LIMIT]}" if notes else ""


def _add_open_button(box: ui.MessageBox, url: object) -> None:
    if _is_safe_http_url(url):
        box.open_button = box.addButton(OPEN_LABEL, QMessageBox.AcceptRole)
        box.open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))


def build_notice(result: dict, current: str = "") -> ui.MessageBox:
    """새 버전 / install_error / killswitch 안내 창을 만든다.

    누른 단추는 호출한 쪽이 download_button(update_button) · open_button · snooze_button · skip_button과 비교한다.
    없는 단추는 None이다. 앱 안 업데이트를 쓸 수 있으면(result['in_app']) 주 단추가 '지금 업데이트'이고,
    아니면 지금처럼 공식 릴리스 페이지를 연다."""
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
    url = result.get("manual_url")
    box.open_button = box.download_button = box.update_button = box.snooze_button = box.skip_button = None
    if kind in ("new_version", "force_update"):
        if result.get("in_app"):
            box.download_button = box.update_button = box.addButton(UPDATE_LABEL, QMessageBox.AcceptRole)
        else:
            _add_open_button(box, url)
    elif _is_safe_http_url(url):
        _add_open_button(box, url)
    if is_update and not result.get("required"):
        box.snooze_button = box.addButton(SNOOZE_LABEL, QMessageBox.ActionRole)
        if result.get("latest"):
            box.skip_button = box.addButton(SKIP_LABEL, QMessageBox.ActionRole)
    close = box.addButton(later, QMessageBox.RejectRole)
    box.setEscapeButton(close)
    box.setDefaultButton(box.download_button or box.open_button or close)
    return box


def build_install_confirm(result: dict) -> ui.MessageBox:
    """검증이 끝난 업데이트를 지금 설치할지 묻는 창."""
    box = _box("업데이트 준비 완료", "새 버전을 설치하고 다시 시작할까요?",
               "배포 파일의 서명과 내용을 확인했습니다. 설치하는 동안 앱이 잠시 종료됩니다." + _notes(result))
    box.install_button = box.addButton("설치하고 다시 시작", QMessageBox.AcceptRole)
    later = box.addButton("나중에", QMessageBox.RejectRole)
    box.setEscapeButton(later)
    box.setDefaultButton(later)
    return box


def build_resume_notice(version: str, manual_url: str = "") -> ui.MessageBox:
    """끝나지 않은 업데이트를 받아 둔 설치 파일로 다시 설치할지 묻는 창."""
    box = _box("업데이트가 끝나지 않았어요", f"v{version} 설치가 도중에 멈췄어요",
               "받아 둔 설치 파일로 다시 설치할 수 있어요. 설치하는 동안 앱이 닫혔다가 다시 열려요. "
               "설정과 기록은 그대로예요.")
    box.open_button = None
    _add_open_button(box, manual_url)
    box.resume_button = box.install_button = box.addButton(RESUME_LABEL, QMessageBox.AcceptRole)
    later = box.addButton("나중에", QMessageBox.RejectRole)
    box.setEscapeButton(later)
    box.setDefaultButton(later)
    return box
