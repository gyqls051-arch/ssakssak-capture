"""마무리 3건: 도크 X 단추, 짧아진 처음 안내, 새 사용자 저장 폴더(사진 > 싹싹캡처)."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton

from ssakkimchi import dock as dock_module
from ssakkimchi import exit_ad, paths, settings
from ssakkimchi.actions import default_hotkeys
from ssakkimchi.app import SsakKimchiApp
from ssakkimchi.guide import GuideDialog
from ssakkimchi.hotkey_dialog import HotkeyDialog
from ssakkimchi.settings_dialog import SettingsDialog
from ssakkimchi.update_check import UpdateAlertPrefs
from test_restart_state import FakeRecorder, REAL_SHOW_EXIT_AD, home, launch  # noqa: F401


def _dock(edge, room):
    dock = dock_module.Dock()
    dock._edge = edge
    screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, *room))
    dock._build_ui(screen)
    return dock


# --- 1. 도크 끝의 X 단추 ---

@pytest.mark.parametrize("edge,room", [
    ("right", (1920, 1032)), ("right", (1366, 728)), ("right", (1366, 768)),
    ("top", (1920, 1032)), ("bottom", (1366, 728)),
])
def test_dock_has_a_visible_quit_button_at_the_end(qapp, edge, room):
    dock = _dock(edge, room)
    assert dock._quit_btn.toolTip() == "싹싹캡처 끄기"
    assert dock._quit_btn.accessibleName() == "싹싹캡처 끄기"
    assert dock.width() <= room[0] - 16 and dock.height() <= room[1] - 16
    dock.show()
    qapp.processEvents()
    assert dock._quit_btn.isVisible()
    QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
    boxes = [QRect(b.mapTo(dock, QPoint(0, 0)), b.size())
             for b in (*dock._buttons.values(), dock._tuck_btn, dock._quit_btn, dock._handle)]
    inside = dock.rect()
    assert all(inside.contains(box) for box in boxes)
    assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert all(min(box.width(), box.height()) >= 28 for box in boxes)
    # 접기(>) 단추와 자리를 나눠 X가 맨 끝에 온다.
    if dock.orientation() == "vertical":
        assert dock._quit_btn.y() > dock._tuck_btn.y()
        assert dock._quit_btn.y() - (dock._tuck_btn.y() + dock._tuck_btn.height()) >= 4
    else:
        assert dock._quit_btn.x() > dock._tuck_btn.x()
        assert dock._quit_btn.x() - (dock._tuck_btn.x() + dock._tuck_btn.width()) >= 4
    dock.hide()


def test_vertical_dock_is_not_cut_on_a_768_high_screen(qapp):
    for room in ((1366, 728), (1366, 768)):
        dock = _dock("right", room)
        assert dock.height() <= room[1] - 16
        assert dock._size.labels is False
        QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        dock.grab()
        box = QRect(dock._quit_btn.mapTo(dock, QPoint(0, 0)), dock._quit_btn.size())
        assert dock.rect().contains(box)
        dock.hide()


def test_dock_quit_button_quits_like_the_menu_and_shows_banner_once(launch, monkeypatch):  # noqa: F811
    app = launch()
    shown = []

    class Banner:
        def exec(self):
            shown.append(1)

    monkeypatch.setattr(exit_ad, "ExitAdDialog", Banner)
    monkeypatch.setattr(SsakKimchiApp, "_show_exit_ad", REAL_SHOW_EXIT_AD)
    app._dock._quit_btn.click()
    app._dock._quit_btn.click()
    assert app._quitting and shown == [1]
    assert not app._dock.is_shown()


def test_dock_quit_button_follows_the_recording_quit_confirmation(launch, monkeypatch):  # noqa: F811
    app = launch()
    app._recorder = FakeRecorder()
    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self))
    monkeypatch.setattr(QMessageBox, "clickedButton",
                        lambda self: next(b for b in self.buttons() if b.text() == "계속 녹화"))
    app._dock._quit_btn.click()
    assert len(asked) == 1 and not app._quitting
    assert (app._recorder.stops, app._recorder.cancelled) == (0, 0)

    monkeypatch.setattr(QMessageBox, "clickedButton",
                        lambda self: next(b for b in self.buttons() if b.text() == "저장하고 종료"))
    app._dock._quit_btn.click()
    assert len(asked) == 2 and app._recorder.stops == 1 and not app._quitting


# --- 2. 짧아진 처음 안내 ---

def test_first_run_guide_is_short_and_has_keycaps(launch, qapp):  # noqa: F811
    app = launch()
    guide = app._guide_dialog
    assert isinstance(guide, GuideDialog) and guide.isVisible()
    assert guide.heading.text() == "이렇게 쓰면 돼요"
    assert guide.windowTitle() == "이렇게 쓰면 돼요"
    labels = [w.text() for w in guide.findChildren(QLabel)]
    buttons = [b.text() for b in guide.findChildren(QPushButton)]
    for word in ("이렇게 쓰면 돼요", "부분 캡처", "전체 캡처", "창 캡처", "스크롤 캡처",
                 "Alt", "1", "2", "3", "4",
                 "캡처하면 바로 복사되고, 폴더에도 저장돼요", "끌 때는 도크의 X"):
        assert word in labels, word
    for gone in ("클립보드", "트레이", "우클릭", "모니터", "Esc", "테스트로 확인", "확인"):
        assert not any(gone in text for text in labels), gone
    assert labels.count("Alt") == 4
    assert guide.folder_button.text() == "저장 폴더 열기"
    assert "저장 폴더 열기" in buttons and "시작하기" in buttons
    assert guide.ok_button.text() == "시작하기"


def test_hotkey_dialog_keeps_the_overlap_help(qapp):
    dialog = HotkeyDialog(default_hotkeys())
    text = "\n".join(w.text() for w in dialog.findChildren(QLabel))
    assert "겹치" in text and "테스트" in text
    dialog.deleteLater()


# --- 3. 새 사용자 저장 폴더 ---

@pytest.fixture
def pictures(monkeypatch, tmp_path):
    folder = tmp_path / "OneDrive" / "Pictures"
    folder.mkdir(parents=True)
    monkeypatch.setattr(paths, "pictures_dir", lambda: folder)
    return folder


@pytest.fixture
def user_home(monkeypatch, tmp_path):
    home_dir = tmp_path / "user"
    home_dir.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    monkeypatch.setenv("HOME", str(home_dir))
    return home_dir / ".ssakkimchi"


def test_new_user_gets_pictures_folder_and_keeps_it(pictures, user_home):
    folder = settings.get_captures_dir()
    expected = (pictures / "싹싹캡처").resolve()
    assert folder.resolve() == expected and folder.is_dir()
    saved = json.loads((user_home / "settings.json").read_text(encoding="utf-8"))
    assert Path(saved["captures_dir"]).resolve() == expected
    # 설정 파일이 생긴 뒤에도 같은 폴더를 이어 쓴다.
    (user_home / "palette.json").write_text("{}", encoding="utf-8")
    assert settings.get_captures_dir().resolve() == expected
    assert settings.saved_elsewhere(folder / "a.png") is False


def test_existing_user_without_settings_file_keeps_the_old_folder(pictures, user_home):
    user_home.mkdir(parents=True)
    (user_home / "palette.json").write_text('{"settings": {"guide_seen": true}}', encoding="utf-8")
    legacy = user_home / "captures"
    legacy.mkdir()
    (legacy / "old.png").write_bytes(b"old")
    assert settings.get_captures_dir().resolve() == legacy.resolve()
    assert (legacy / "old.png").read_bytes() == b"old"
    assert not (pictures / "싹싹캡처").exists()
    assert not (user_home / "settings.json").exists()


def test_existing_captures_folder_alone_keeps_the_old_default(pictures, user_home):
    legacy = user_home / "captures"
    legacy.mkdir(parents=True)
    assert settings.get_captures_dir().resolve() == legacy.resolve()
    assert not (pictures / "싹싹캡처").exists()
    assert not (user_home / "settings.json").exists()


def test_existing_settings_file_without_folder_keeps_the_old_default(pictures, user_home):
    user_home.mkdir(parents=True)
    (user_home / "settings.json").write_text("{}", encoding="utf-8")
    assert settings.get_captures_dir().resolve() == (user_home / "captures").resolve()
    assert not (pictures / "싹싹캡처").exists()
    assert json.loads((user_home / "settings.json").read_text(encoding="utf-8")) == {}


def test_unusable_pictures_falls_back_to_the_old_folder(monkeypatch, user_home, tmp_path):
    blocked = tmp_path / "blocked"
    blocked.write_text("파일이라 폴더가 아님", encoding="utf-8")
    monkeypatch.setattr(paths, "pictures_dir", lambda: blocked)
    folder = settings.get_captures_dir()
    legacy = user_home / "captures"
    assert folder.resolve() == legacy.resolve() and folder.is_dir()
    saved = json.loads((user_home / "settings.json").read_text(encoding="utf-8"))
    assert Path(saved["captures_dir"]).resolve() == legacy.resolve()


def test_missing_pictures_folder_falls_back_to_the_old_folder(monkeypatch, user_home):
    monkeypatch.setattr(paths, "pictures_dir", lambda: None)
    folder = settings.get_captures_dir()
    assert folder.resolve() == (user_home / "captures").resolve()


def test_settings_and_guide_show_pictures_folder_in_plain_words(pictures, qapp):
    folder = (pictures / "싹싹캡처").resolve()
    folder.mkdir()
    dialog = SettingsDialog("1.0.9", UpdateAlertPrefs(), folder, True)
    assert dialog.folder_button.text() == "사진 > 싹싹캡처"
    assert dialog.folder_button.toolTip() == str(folder)
    dialog.deleteLater()
    guide = GuideDialog(folder)
    assert guide.folder_label.text() == "사진 > 싹싹캡처"
    assert guide.folder_label.toolTip() == str(folder)
    guide.deleteLater()
