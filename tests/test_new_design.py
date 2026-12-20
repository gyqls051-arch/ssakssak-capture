"""새 화면: 모든 기능에 닿는지, 화면에 들어가는지, 클릭을 막지 않는지, 이름과 식별자가 맞는지."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QContextMenuEvent, QImage, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QWidget

from conftest import ROOT
from ssakkimchi import actions, app as app_module, dock as dock_module, exit_ad, settings_dialog, ui, update_dialog
from ssakkimchi.capture_preview import CapturePreview
from ssakkimchi.hotkey_dialog import HotkeyDialog
from ssakkimchi.ocr_result_dialog import OcrResultDialog
from ssakkimchi.recording_pill import RecordingPill
from ssakkimchi.tokens import APP_NAME, APP_USER_MODEL_ID
from ssakkimchi.update_check import UpdateAlertPrefs
from test_restart_state import home, launch  # noqa: F401

PREFS = UpdateAlertPrefs()


@pytest.fixture
def ring(qapp):
    made = ui.FocusRing()
    qapp.focusChanged.connect(made.on_focus_changed)
    yield made
    qapp.focusChanged.disconnect(made.on_focus_changed)
    made.follow(None)


# --- 기능이 빠지지 않았는지 ---

def test_every_action_is_on_the_dock_and_connected(launch, monkeypatch):  # noqa: F811
    app = launch()
    started = []
    names = {"region": "start_region_capture", "full": "start_full_capture", "window": "start_window_capture",
             "scroll": "start_scroll_capture", "record": "start_record_video", "gif": "start_record_gif",
             "color": "start_color_pick", "distance": "start_distance_measure", "ocr": "start_ocr_capture",
             "settings": "open_settings", "layout": "_toggle_dock_layout"}
    for key, name in names.items():
        monkeypatch.setattr(app, name, lambda k=key: started.append(k))
    assert set(app._dock._buttons) == set(names) and {a.key for a in actions.ACTIONS} < set(names)
    for button in list(app._dock._buttons.values()):
        button.click()
    assert started == list(app._dock._buttons)


def test_dock_menu_keeps_every_command(launch, monkeypatch):  # noqa: F811
    app = launch()
    seen = []
    monkeypatch.setattr(ui.Menu, "exec", lambda self, *_a: seen.extend(a.text() for a in self.actions() if a.text()))
    monkeypatch.setattr("ssakkimchi.system_integration.get_prtsc_routes_to_snipping", lambda: True)
    app._dock.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Keyboard, QPoint(1, 1)))
    for word in ("가장자리에 숨기기", "도크 닫기", "저장 폴더 열기", "저장 경로 변경", "설정…", "단축키 설정", "PrtSc",
                 "업데이트 설정", "정보 / 진단", f"{APP_NAME} 종료"):
        assert any(word in text for text in seen), word


def test_settings_reach_the_old_commands(launch, monkeypatch, tmp_path):  # noqa: F811
    app = launch()
    done = []
    for name in ("open_hotkey_dialog", "show_about_dialog", "take_over_prtsc_key", "release_prtsc_key"):
        monkeypatch.setattr(app, name, lambda n=name: done.append(n))
    monkeypatch.setattr(app._dock, "open_captures_dir", lambda: done.append("open"))
    monkeypatch.setattr(app._dock, "change_captures_dir", lambda parent: done.append("change"))
    route = [True]
    monkeypatch.setattr(app_module, "get_prtsc_routes_to_snipping", lambda: route[0])
    monkeypatch.setattr(app, "_captures_folder", lambda: tmp_path / "그림")

    def use(dialog):
        assert "그림" in dialog.folder_button.text() and str(tmp_path) in dialog.folder_button.toolTip()
        route[0] = False  # Windows 설정이 바뀌면 단추도 되돌리기로 바뀐다
        for button in (dialog.folder_button, dialog.folder_open_button, dialog.hotkeys_button,
                       dialog.prtsc_button, dialog.prtsc_button, dialog.about_button):
            button.click()

    monkeypatch.setattr(app_module.SettingsDialog, "exec", use)
    app.open_settings()
    assert done == ["change", "open", "open_hotkey_dialog", "take_over_prtsc_key", "release_prtsc_key",
                    "show_about_dialog"]


# --- 화면에 들어가는지, 가리지 않는지 ---

@pytest.mark.parametrize("edge", ["right", "top"])
@pytest.mark.parametrize("room,labels", [((1920, 1032), True), ((1280, 680), None), ((911, 472), False), ((683, 344), False), ((600, 300), False),
                                         ((344, 560), False)])
def test_dock_picks_a_size_that_fits(qapp, edge, room, labels):
    dock = dock_module.Dock()
    dock._edge = edge
    screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, *room))
    dock._build_ui(screen)
    assert dock.width() <= room[0] - 16 and dock.height() <= room[1] - 16
    assert labels is None or dock._size.labels is labels
    inside = dock.rect()
    QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
    dock.grab()
    boxes = [QRect(b.mapTo(dock, QPoint(0, 0)), b.size()) for b in (*dock._buttons.values(), dock._tuck_btn, dock._handle)]
    assert all(inside.contains(box) for box in boxes)
    assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert all(min(box.width(), box.height()) >= 28 for box in boxes)


def test_corners_are_fully_transparent_so_clicks_pass(qapp):
    """Windows는 완전히 투명한 픽셀의 클릭만 아래 창으로 넘긴다."""
    pill = RecordingPill()
    preview = CapturePreview()
    preview.show_capture(QImage(300, 200, QImage.Format_RGB32), None)
    for widget in (dock_module.Dock(), pill, preview):
        widget.grab()
        picture = QImage(widget.size(), QImage.Format_ARGB32_Premultiplied)
        picture.fill(Qt.transparent)
        widget.render(picture, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        w, h = widget.width(), widget.height()
        assert [picture.pixelColor(x, y).alpha() for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))] == [0] * 4
        assert picture.pixelColor(w // 2, 4).alpha() == 255  # 투명한 여백을 두르지 않는다
    preview.hide()


def test_own_windows_are_kept_out_of_captures(monkeypatch, qapp):
    from ssakkimchi import capture_preview, color_picker, distance_overlay, hover_label, palette_panel
    from ssakkimchi import recording_pill, tuck_strip, window_capture
    hidden = []
    for module in (dock_module, capture_preview, color_picker, distance_overlay, hover_label, palette_panel,
                   recording_pill, tuck_strip, window_capture):
        monkeypatch.setattr(module, "exclude_from_capture", lambda w: hidden.append(type(w).__name__))
    dock_module.Dock(), CapturePreview(), color_picker.ColorPickerOverlay(), distance_overlay.DistanceOverlay()
    palette_panel.PalettePanel(), RecordingPill(), window_capture.WindowCaptureSession()
    assert {"Dock", "TuckStripWindow", "DockHoverLabel", "CapturePreview", "ColorPickerOverlay", "DistanceOverlay",
            "PalettePanel", "RecordingPill", "_HighlightOverlay", "_HintBanner"} <= set(hidden)


def test_settings_shrink_on_a_short_screen(monkeypatch, qapp):
    real = settings_dialog.QGuiApplication.primaryScreen()
    heights = []
    for height in (1032, 420):
        screen = SimpleNamespace(availableGeometry=lambda h=height: QRect(0, 0, 900, h))
        monkeypatch.setattr(settings_dialog.QGuiApplication, "primaryScreen", staticmethod(lambda s=screen: s))
        dialog = settings_dialog.SettingsDialog("1.0.7", PREFS, None, True)
        heights.append((dialog.body.itemAt(0).widget().height(), dialog.height()))
        assert dialog.height() <= height
    assert real is not None and heights[1][0] < heights[0][0]


def test_long_file_name_keeps_its_extension(qapp):
    label = ui.ElidedLabel("아주 긴 캡처 파일 이름 " * 8 + ".png")
    label.resize(180, 24)
    assert "…" in label.shown_text() and label.shown_text().endswith(".png")
    assert label.toolTip() == label.text()


def test_failed_save_is_not_called_done_and_still_offers_the_folder(qapp, monkeypatch):
    preview = CapturePreview()
    opened = []
    monkeypatch.setattr("ssakkimchi.capture_preview.os.startfile", lambda path: opened.append(path), raising=False)
    monkeypatch.setattr("ssakkimchi.settings.get_captures_dir", lambda: Path("C:/captures"))
    preview.show_capture(QImage(40, 20, QImage.Format_RGB32), None, "부분 캡처 저장 완료")
    assert "완료" not in preview._title.text() and not preview._open_btn.isHidden()
    meta = preview._meta.text()
    assert "파일 저장 실패" not in meta and "클립보드에는 복사됨" in meta
    preview._open_btn.click()
    assert opened == ["C:\\captures"]
    preview.hide()


def test_preview_shows_kind_and_time_before_the_file_name(qapp):
    preview = CapturePreview()
    path = Path("2026-12-20_15-32-05_region_ab12cd.png")
    preview.show_capture(QImage(40, 20, QImage.Format_RGB32), path, "부분 캡처 저장 완료")
    meta = preview._meta.text()
    assert meta.startswith("부분 캡처 · 2026-12-20 15:32:05\n")
    assert path.name in meta and "클립보드에도 복사됨" in meta
    preview.hide()


# --- 키보드 ---

def test_focus_ring_follows_tab_but_not_the_mouse(qapp, ring):
    dialog = HotkeyDialog(actions.default_hotkeys())
    dialog.show()
    dialog.activateWindow()
    QTest.qWaitForWindowActive(dialog)
    first = dialog.focusWidget()
    QTest.keyClick(dialog, Qt.Key_Tab)
    target = dialog.focusWidget()
    assert target is not first and ring.isVisible()
    assert ring.geometry().contains(QRect(target.mapTo(dialog, QPoint(0, 0)), target.size()))
    ring._keyboard = False
    ring.on_focus_changed(None, next(b for b in dialog.findChildren(QPushButton) if b.text() == "취소"))
    assert not ring.isVisible()
    dialog.reject()


@pytest.mark.parametrize("make", [
    lambda: settings_dialog.SettingsDialog("1.0.7", PREFS),
    lambda: HotkeyDialog(actions.default_hotkeys()),
    lambda: OcrResultDialog("글자"),
    lambda: exit_ad.ExitAdDialog(),
    lambda: update_dialog.build_notice({"kind": "new_version", "latest": "9.9.9"}, "1.0.7"),
])
def test_escape_and_close_button_close_every_window(qapp, make):
    for leave in (lambda w: QTest.keyClick(w, Qt.Key_Escape), lambda w: w.close_button.click()):
        window = make()
        window.setAttribute(Qt.WA_DeleteOnClose, False)
        window.show()
        leave(window)
        assert not window.isVisible()
        assert window.close_button.accessibleName() == "닫기"


def test_reset_starts_on_cancel(qapp, monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self.defaultButton().text()))
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: None)
    dialog = HotkeyDialog({**actions.default_hotkeys(), "region": "<ctrl>+q"})
    dialog._reset_defaults()
    assert asked == ["취소"] and dialog.result_bindings()["region"] == "<ctrl>+q"


# --- 이름, 글꼴, 식별자 ---

def test_font_is_bundled_with_its_license(qapp):
    assert ui.family().startswith("Pretendard")
    assert "SIL OPEN FONT LICENSE" in ui.asset_path("fonts", "LICENSE.txt").read_text(encoding="utf-8").upper()
    assert "Pretendard" in (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")


def test_names_change_but_update_identity_does_not(launch):  # noqa: F811
    import update_product
    from ssakkimchi.version import VERSION
    info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
    setup = (ROOT / "tools/installer.iss").read_text(encoding="utf-8")
    common = (ROOT / "installer_common.iss").read_text(encoding="utf-8")
    root_iss = (ROOT / "installer.iss").read_text(encoding="utf-8")
    app = launch()
    assert app._update.current == VERSION and not hasattr(app, "_update_client")
    assert f"'ProductName','{APP_NAME}'" in info and update_product.PRODUCT == "SsakSsakCapture"
    assert "VersionInfoProductName={#MyAppName}" in common
    assert '#include "installer_common.iss"' in root_iss
    assert f"'FileDescription','{APP_NAME}'" in info and "041204B0" in info
    assert f'#define MyAppName "{APP_NAME}"' in setup
    assert f'#define MyAppExeName "{update_product.EXE_NAME}"' in setup
    assert '#define MyAppId "{{B7A4F5E2-9C2D-4B1A-8E3F-1F2A3B4C5D6E}"' in setup
    assert '#define MyFileName "싹싹김치 캡처"' in setup and '#define MyDirName "싹싹김치 캡처"' in setup
    assert r"DefaultDirName={autopf}\{#MyDirName}" in common
    assert 'ValueName: "{#MyFileName}"' in setup
    # 시작 메뉴에는 폴더 없이 바로가기 하나만 둔다(예전의 싹싹캡처\싹싹캡처 이중 폴더 없음).
    icons = setup.split("[Icons]")[1].split("[Registry]")[0]
    assert 'Name: "{autoprograms}\{#MyAppName}"' in icons and "{group}" not in icons
    assert "제거" not in icons
    assert re.findall(r'AppUserModelID: "([^"]+)"', setup) == [APP_USER_MODEL_ID] * 2
    # 옛 바로가기는 이 앱을 가리킬 때만 지우고, 옛 폴더는 비었을 때만 지운다.
    deletes = setup.split("[InstallDelete]")[1].split("[Icons]")[0]
    lines = [line for line in deletes.splitlines() if line.startswith("Type:")]
    links = [line for line in lines if ".lnk" in line]
    assert len(links) == 10 and all("Check: IsOurShortcut(" in line for line in links)
    desktop_deletes = [line for line in links if "{userdesktop}" in line]
    assert len(desktop_deletes) == 2 and all("Tasks: desktopicon" in line for line in desktop_deletes)
    dirs = [line for line in lines if line.startswith("Type: dirifempty;")]
    assert len(dirs) == 3 and all("{app}" not in line for line in dirs)
    icon_lines = [line for line in icons.splitlines() if line.startswith("Name:")]
    assert len(icon_lines) == 2 and all("Check: IsOurShortcutOrMissing(" in line for line in icon_lines)
    assert "function IsOurShortcutOrMissing(" in setup
    assert "function IsOurShortcut(" in setup and "IsUntouchedShortcut" not in setup
