"""마무리 점검: 첫 실행 안내, 단축키 겹침, 보조 모니터 배치, 배율, 저장 경로, 지연 로드."""
import json
import math
import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from conftest import ROOT
from ssakkimchi import (actions, capture_preview, capture_storage, coords, distance_overlay, full_capture,
                        hotkeys, region_capture, safe_json, settings, toast, update_check, window_capture)
from ssakkimchi.guide import GuideDialog
from ssakkimchi.tokens import APP_NAME
from test_restart_state import home, launch  # noqa: F401 (pytest fixture)


def image(w=60, h=40):
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(0xFF336699)
    return img


# --- 1. 첫 실행 안내 ---

def test_first_run_guide_shows_once_and_can_be_reopened(launch, home, qapp):  # noqa: F811
    app = launch()
    guide = app._guide_dialog
    assert isinstance(guide, GuideDialog) and guide.isVisible()
    text = "\n".join(label.text() for label in guide.findChildren(QLabel))
    for word in ("이렇게 쓰면 돼요", "부분 캡처", "전체 캡처", "창 캡처", "스크롤 캡처",
                 "캡처하면 바로 복사되고, 폴더에도 저장돼요", "끌 때는 도크의 X"):
        assert word in text, word

    opened = []
    app._dock.open_captures_dir = lambda: opened.append(1)
    guide.folder_button.click()
    assert opened == [1]

    guide.ok_button.click()
    assert app._guide_dialog is None and app._data["settings"]["guide_seen"] is True

    again = launch()
    assert again._guide_dialog is None  # 두 번째 실행에는 저절로 뜨지 않는다
    again.show_guide()
    assert again._guide_dialog is not None and again._guide_dialog.isVisible()
    again.quit()
    assert again._guide_dialog is None


def test_guide_opened_from_settings_works_while_settings_is_modal(launch, home, qapp):  # noqa: F811
    """설정은 exec() 모달이다. 거기서 연 안내도 부모를 설정으로 둬 버튼이 눌려야 한다."""
    app = launch()
    if app._guide_dialog is not None:
        app._guide_dialog.close()
    opened, seen = [], {}
    app._dock.open_captures_dir = lambda: opened.append(1)

    def use_settings():
        settings_dialog = app._settings_dialog
        seen["modal"] = QApplication.activeModalWidget() is settings_dialog
        QTest.mouseClick(settings_dialog.guide_button, Qt.LeftButton)
        guide = app._guide_dialog
        seen["opened"] = guide is not None and guide.isVisible()
        seen["parent"] = guide is not None and guide.parent() is settings_dialog
        seen["still_modal"] = QApplication.activeModalWidget() is settings_dialog
        if guide is not None:
            QTest.mouseClick(guide.folder_button, Qt.LeftButton)
            QTest.mouseClick(guide.ok_button, Qt.LeftButton)
        seen["closed"] = app._guide_dialog is None
        settings_dialog.reject()

    QTimer.singleShot(50, use_settings)
    app.open_settings()
    assert seen == {"modal": True, "opened": True, "parent": True,
                    "still_modal": True, "closed": True}
    assert opened == [1]
    assert app._settings_dialog is None and app._guide_dialog is None


def test_guide_closes_with_the_settings_window(launch, home, qapp):  # noqa: F811
    app = launch()
    if app._guide_dialog is not None:
        app._guide_dialog.close()

    def use_settings():
        settings_dialog = app._settings_dialog
        QTest.mouseClick(settings_dialog.guide_button, Qt.LeftButton)
        assert app._guide_dialog is not None and app._guide_dialog.parent() is settings_dialog
        settings_dialog.reject()

    QTimer.singleShot(50, use_settings)
    app.open_settings()
    assert app._guide_dialog is None


def test_guide_opened_before_settings_is_moved_above_it(launch, home, qapp):  # noqa: F811
    app = launch()
    guide = app._guide_dialog
    assert guide is not None and guide.parent() is None

    def use_settings():
        settings_dialog = app._settings_dialog
        assert app._guide_dialog is guide and guide.parent() is settings_dialog
        assert guide.isVisible()
        QTest.mouseClick(guide.ok_button, Qt.LeftButton)
        settings_dialog.reject()

    QTimer.singleShot(50, use_settings)
    app.open_settings()
    assert app._guide_dialog is None


# --- 2. 단축키 겹침 ---

def test_duplicate_hotkeys_are_refused_not_silently_overwritten(qapp, monkeypatch):
    listeners = []

    class Listener:
        def __init__(self, mapping, **_options):
            self.mapping = mapping
            listeners.append(self)

        def start(self):
            pass

        stop = start

    monkeypatch.setattr(hotkeys._pkb, "GlobalHotKeys", Listener)
    manager = hotkeys.HotkeyManager()
    ok = manager.start({"region": "<alt>+1", "full": "<alt>+1", "color": "<alt>+5"})
    assert ok
    assert set(manager.rejected) == {"region", "full"} and manager.duplicates == ["<alt>+1"]
    assert manager.registered == {"color": "<alt>+5"}
    assert "<alt>+1" not in listeners[0].mapping and "<alt>+5" in listeners[0].mapping
    manager.stop()


def test_same_keys_in_another_order_are_still_a_duplicate(qapp, monkeypatch):
    """pynput은 Ctrl+Shift+1과 Shift+Ctrl+1을 같은 조합으로 읽는다."""
    listeners = []

    class Listener:
        def __init__(self, mapping, **_options):
            self.mapping = mapping
            listeners.append(self)

        def start(self):
            pass

        stop = start

    monkeypatch.setattr(hotkeys._pkb, "GlobalHotKeys", Listener)
    manager = hotkeys.HotkeyManager()
    ok = manager.start({"region": "<ctrl>+<shift>+1", "full": "<shift>+<ctrl>+1", "color": "<alt>+5"})
    assert ok
    assert set(manager.rejected) == {"region", "full"}
    assert manager.registered == {"color": "<alt>+5"}
    assert "<ctrl>+<shift>+1" not in listeners[0].mapping and "<shift>+<ctrl>+1" not in listeners[0].mapping
    manager.stop()

    from ssakkimchi.hotkey_dialog import HotkeyDialog
    conflicts = HotkeyDialog._find_conflicts({"region": "<ctrl>+<shift>+1", "full": "<shift>+<ctrl>+1"})
    assert len(conflicts) == 1 and set(next(iter(conflicts.values()))) == {"region", "full"}


def test_duplicate_hotkey_message_tells_the_user(launch):  # noqa: F811
    app = launch()
    bindings = app._current_hotkey_bindings()
    bindings["full"] = bindings["region"]
    app._apply_hotkeys(bindings)
    text = app._rejected_hotkeys_text()
    assert "같은 단축키를 여러 동작에" in text and "부분 캡처" in text and "전체 캡처" in text


def test_cleared_hotkeys_are_not_called_a_failure(launch):  # noqa: F811
    app = launch()
    app.toasts.clear()
    app._data["settings"]["hotkeys"] = {a.key: "" for a in actions.ACTIONS}
    app.start()
    assert not any("등록 실패" in text for text in app.toasts)


def test_tray_has_full_and_window_captures(launch):  # noqa: F811
    app = launch()
    texts = [a.text() for a in app._tray._menu.actions() if a.text()]
    assert "전체 캡처\tAlt+2" in texts and "창 캡처\tAlt+3" in texts and f"{APP_NAME} 종료" in texts
    assert set(app._tray._actions) >= {"full", "window", "region", "color", "record", "gif"}


# --- 3. 보조 모니터·배율 ---

class FakeScreen:
    def __init__(self, geometry, ratio):
        self._g, self._r = geometry, ratio

    def geometry(self):
        return QRect(self._g)

    def availableGeometry(self):
        return QRect(self._g)

    def devicePixelRatio(self):
        return self._r

    def name(self):
        return "fake"


@pytest.fixture
def two_screens(monkeypatch):
    primary = FakeScreen(QRect(0, 0, 1920, 1040), 1.0)
    second = FakeScreen(QRect(1920, 0, 1707, 960), 1.5)
    monkeypatch.setattr(capture_preview.QGuiApplication, "screenAt", staticmethod(lambda _p: second))
    monkeypatch.setattr(capture_preview.QGuiApplication, "primaryScreen", staticmethod(lambda: primary))
    monkeypatch.setattr(toast.QGuiApplication, "screenAt", staticmethod(lambda _p: second))
    monkeypatch.setattr(toast.QGuiApplication, "primaryScreen", staticmethod(lambda: primary))
    monkeypatch.setattr(window_capture.QGuiApplication, "screenAt", staticmethod(lambda _p: second))
    monkeypatch.setattr(window_capture.QGuiApplication, "primaryScreen", staticmethod(lambda: primary))
    return primary, second


def test_preview_and_toast_open_on_the_capture_monitor(qapp, two_screens):
    _primary, second = two_screens
    preview = capture_preview.CapturePreview()
    preview.show_capture(image(), Path("a.png"), "저장 완료")
    avail = second.availableGeometry()
    assert preview.x() >= avail.x()
    assert preview.x() + preview.width() == avail.x() + avail.width() - capture_preview.EDGE_MARGIN
    assert preview.y() + preview.height() == avail.y() + avail.height() - capture_preview.EDGE_MARGIN
    preview.hide()

    toast.Toast.show_text("안내", duration_ms=100)
    tip = toast.Toast._instance
    assert tip.x() >= avail.x() and tip.x() + tip.width() <= avail.x() + avail.width()
    tip.hide()


def test_window_hint_opens_on_the_capture_monitor(qapp, two_screens):
    _primary, second = two_screens
    banner = window_capture._HintBanner()
    banner.begin()
    avail = second.availableGeometry()
    assert banner.x() == avail.x() + (avail.width() - banner.width()) // 2
    banner.hide()


def test_region_overlay_reports_and_crops_in_physical_pixels(qapp, monkeypatch):
    overlay = region_capture.RegionCaptureOverlay()
    overlay._dpr = 1.5
    overlay._virtual_geom = QRect(1920, 0, 1707, 960)
    overlay.setGeometry(overlay._virtual_geom)

    frozen = image(2560, 1440)
    cropped = overlay._crop_frozen(frozen, QRect(100, 100, 200, 150))
    assert (cropped.width(), cropped.height()) == (300, 225)

    grabbed = []
    monkeypatch.setattr(region_capture, "screen_physical_geometry", lambda _s: QRect(1920, 0, 2560, 1440))
    monkeypatch.setattr(region_capture, "grab_qimage", lambda region: grabbed.append(region) or QImage())
    overlay._screen = object()
    overlay._grab(QRect(100, 100, 200, 150))
    assert grabbed == [{"left": 2070, "top": 150, "width": 300, "height": 225}]

    shown = []
    monkeypatch.setattr(region_capture.ui, "paint_capsule", lambda _p, text, *_a, **_k: shown.append(text))
    canvas = QImage(800, 600, QImage.Format_ARGB32)
    painter = QPainter(canvas)
    overlay._draw_size_badge(painter, QRect(100, 100, 200, 150))
    painter.end()
    assert shown == ["300 × 225"]

    cancelled = []
    overlay.cancelled.connect(lambda: cancelled.append(1))
    overlay.mousePressEvent(SimpleNamespace(button=lambda: Qt.RightButton))
    assert cancelled == [1] and not overlay.isVisible()


def test_distance_is_reported_in_physical_pixels(qapp):
    overlay = distance_overlay.DistanceOverlay()
    overlay._dpr = 1.5
    overlay._start = QPoint(10, 10)
    measured = []
    overlay.measured.connect(lambda dx, dy, dist: measured.append((dx, dy, dist)))
    event = SimpleNamespace(button=lambda: Qt.LeftButton,
                            position=lambda: SimpleNamespace(toPoint=lambda: QPoint(110, 60)))
    overlay.mousePressEvent(event)
    assert measured == [(150, 75, math.hypot(150, 75))]


def test_window_highlight_aligns_on_scaled_second_monitor(qapp, monkeypatch):
    screen = FakeScreen(QRect(1920, 0, 1707, 960), 1.5)
    monkeypatch.setattr(coords, "_screen_pairs", lambda: [(screen, QRect(1920, 0, 2560, 1440))])
    monkeypatch.setattr(window_capture, "virtual_desktop_geometry", lambda: QRect(0, 0, 3627, 960))
    session = window_capture.WindowCaptureSession()
    highlight = session._highlight
    highlight._virtual_geom = QRect(0, 0, 3627, 960)
    highlight.setGeometry(highlight._virtual_geom)
    highlight.set_target((2070, 150, 2670, 600))
    assert highlight._target_rect == QRect(2020, 100, 400, 300)
    highlight.hide()


def test_full_and_window_capture_use_physical_monitor_coordinates(monkeypatch, qapp):
    screen = FakeScreen(QRect(1920, 0, 1707, 960), 1.5)
    monkeypatch.setattr(coords, "_physical_rect_for", lambda s: QRect(1920, 0, 2560, 1440) if s is screen else None)
    regions = []
    monkeypatch.setattr(full_capture, "grab_qimage", lambda region: regions.append(region) or image())
    full_capture.capture_screen_image(screen)
    assert regions == [{"left": 1920, "top": 0, "width": 2560, "height": 1440}]

    monkeypatch.setattr(coords, "_screen_pairs", lambda: [(screen, QRect(1920, 0, 2560, 1440))])
    assert coords.physical_to_logical_rect(QRect(2070, 150, 600, 450)) == QRect(2020, 100, 400, 300)


def test_preview_says_the_picture_was_copied(launch):  # noqa: F811
    app = launch()
    app._on_region_captured(image())
    assert "클립보드에도 복사됨" in app._preview._meta.text()


# --- 4. 저장 경로·임시 파일 ---

def test_captures_dir_refuses_system_folders(monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for bad in (Path(os.environ["SystemRoot"]) / "System32", Path("\\\\?\\C:\\captures"),
                Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "captures", Path("captures")):
        assert settings.set_captures_dir(bad) is False
        assert settings.get_captures_dir() == settings.default_captures_dir()

    good = tmp_path / "내 캡처"
    assert settings.set_captures_dir(good) is True
    assert settings.get_captures_dir() == good and good.is_dir()


def test_relative_saved_folder_is_migrated_not_dropped(monkeypatch, tmp_path):
    """1.0.9 이하가 상대 경로로 적어 둔 저장 폴더는 그때 쓰던 작업 폴더 기준으로 이관한다."""
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    user_root = tmp_path / "user" / ".ssakkimchi"
    user_root.mkdir(parents=True)
    (user_root / "settings.json").write_text('{"captures_dir": "existing-captures"}', encoding="utf-8")

    expected = (work / "existing-captures").resolve()
    assert settings.get_captures_dir() == expected and expected.is_dir()
    saved = json.loads((user_root / "settings.json").read_text(encoding="utf-8"))
    assert Path(saved["captures_dir"]) == expected
    assert settings.saved_elsewhere(expected / "a.png") is False

    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.chdir(other)
    assert settings.get_captures_dir() == expected
    assert settings.saved_elsewhere(other / "a.png") is True


def test_new_folder_chosen_while_migrating_is_not_overwritten(monkeypatch, tmp_path):
    """이관이 첫 값을 읽고 경로를 푸는 사이에 사용자가 새 폴더를 골라도 그 값을 지우지 않는다."""
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    user_root = tmp_path / "user" / ".ssakkimchi"
    user_root.mkdir(parents=True)
    settings_file = user_root / "settings.json"
    settings_file.write_text('{"captures_dir": "existing-captures", "other": 1}', encoding="utf-8")
    new_folder = tmp_path / "새 폴더"
    real_resolve = settings.resolved_safe_path
    chosen = []

    def resolve_and_choose(candidate):
        resolved = real_resolve(candidate)
        if not chosen:
            chosen.append(candidate)
            assert settings.set_captures_dir(new_folder) is True
        return resolved

    monkeypatch.setattr(settings, "resolved_safe_path", resolve_and_choose)
    settings.get_captures_dir()
    saved = json.loads(settings_file.read_text(encoding="utf-8"))
    assert saved["captures_dir"] == str(new_folder.resolve())
    assert saved["other"] == 1


def test_folder_choice_does_not_wait_for_slow_path_lookup(monkeypatch, tmp_path):
    """배경 녹화 복구가 네트워크 경로를 푸는 동안에도 로컬 폴더 선택은 잠금을 기다리지 않는다."""
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    user_root = tmp_path / "user" / ".ssakkimchi"
    user_root.mkdir(parents=True)
    settings_file = user_root / "settings.json"
    settings_file.write_text('{"captures_dir": "existing-captures", "other": 1}', encoding="utf-8")
    new_folder = tmp_path / "새 폴더"
    real_resolve = settings.resolved_safe_path
    entered, release = threading.Event(), threading.Event()

    def slow_resolve(candidate):
        if threading.current_thread().name == "recover-recordings":
            entered.set()
            release.wait(5)
        return real_resolve(candidate)

    monkeypatch.setattr(settings, "resolved_safe_path", slow_resolve)
    recovery = threading.Thread(target=settings.get_captures_dir, name="recover-recordings", daemon=True)
    recovery.start()
    chosen = []
    try:
        assert entered.wait(5)
        chooser = threading.Thread(target=lambda: chosen.append(settings.set_captures_dir(new_folder)),
                                   name="settings-dialog", daemon=True)
        chooser.start()
        chooser.join(1.0)
        assert not chooser.is_alive(), "폴더 선택이 배경 경로 조회를 기다리며 멈췄다"
    finally:
        release.set()
        recovery.join(5)
    assert chosen == [True]
    saved = json.loads(settings_file.read_text(encoding="utf-8"))
    assert saved == {"captures_dir": str(new_folder.resolve()), "other": 1}


def test_setting_folder_does_not_block_reading_settings(monkeypatch, tmp_path):
    """설정 변경이 새 경로를 푸는 동안에도 설정 읽기는 잠금을 기다리지 않는다."""
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    user_root = tmp_path / "user" / ".ssakkimchi"
    user_root.mkdir(parents=True)
    settings_file = user_root / "settings.json"
    old_folder = tmp_path / "old"
    settings_file.write_text(json.dumps({"captures_dir": str(old_folder)}), encoding="utf-8")
    real_resolve = settings.resolved_safe_path
    entered, release = threading.Event(), threading.Event()

    def slow_resolve(candidate):
        if threading.current_thread().name == "settings-dialog":
            entered.set()
            release.wait(5)
        return real_resolve(candidate)

    monkeypatch.setattr(settings, "resolved_safe_path", slow_resolve)
    saved, reads = [], []
    dialog = threading.Thread(target=lambda: saved.append(settings.set_captures_dir(tmp_path / "새 폴더")),
                              name="settings-dialog", daemon=True)
    dialog.start()
    try:
        assert entered.wait(5)
        reader = threading.Thread(target=lambda: reads.append(settings.saved_elsewhere(tmp_path / "a.png")),
                                  name="recover-recordings", daemon=True)
        reader.start()
        reader.join(1.0)
        assert not reader.is_alive(), "설정 읽기가 경로 풀이를 기다리며 멈췄다"
    finally:
        release.set()
        dialog.join(5)
    assert saved == [True]
    assert reads == [True]


def test_migration_skips_writing_when_settings_cannot_be_read_again(monkeypatch, tmp_path):
    """이관의 두 번째 읽기가 실패하면 기존 설정을 빈 값으로 덮어쓰지 않는다."""
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    user_root = tmp_path / "user" / ".ssakkimchi"
    user_root.mkdir(parents=True)
    settings_file = user_root / "settings.json"
    original = '{"captures_dir": "existing-captures", "other": "keep"}'
    settings_file.write_text(original, encoding="utf-8")
    real_read = safe_json._read_bytes
    reads = []

    def flaky_read(path):
        reads.append(path)
        if len(reads) > 1:
            raise PermissionError("busy")
        return real_read(path)

    monkeypatch.setattr(safe_json, "_read_bytes", flaky_read)
    settings.get_captures_dir()
    assert settings_file.read_text(encoding="utf-8") == original


def test_unusable_saved_folder_reports_the_actual_location(monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    user_root = tmp_path / ".ssakkimchi"
    user_root.mkdir(parents=True)
    bad = Path(os.environ["SystemRoot"]) / "ssakkimchi-captures"
    (user_root / "settings.json").write_text(json.dumps({"captures_dir": str(bad)}), encoding="utf-8")
    default = settings.default_captures_dir()
    assert settings.get_captures_dir() == default
    assert settings.saved_elsewhere(default / "x.png") is True
    assert settings.saved_elsewhere(tmp_path / "elsewhere.png") is True


def test_save_image_swaps_in_only_after_the_file_is_complete(monkeypatch, tmp_path):
    folder = tmp_path / "captures"
    folder.mkdir()
    monkeypatch.setattr(capture_storage, "captures_dir", lambda: folder)
    seen_during_save = []

    class Image:
        def isNull(self):
            return False

        def save(self, path, _fmt):
            seen_during_save.append(sorted(p.name for p in folder.iterdir()))
            Path(path).write_bytes(b"png")
            return True

    path = capture_storage.save_image(Image(), "region")
    assert path is not None and path.parent == folder and path.read_bytes() == b"png"
    assert seen_during_save == [[f".{path.name}.part"]]
    assert sorted(p.name for p in folder.iterdir()) == [path.name]


def test_save_image_never_overwrites_an_existing_picture(monkeypatch, tmp_path):
    """같은 시각·같은 무작위 꼬리의 최종 이름이 이미 있어도 원본을 남기고 다음 이름에 저장한다."""
    folder = tmp_path / "captures"
    folder.mkdir()
    monkeypatch.setattr(capture_storage, "captures_dir", lambda: folder)
    stamp = "2026-12-20_12-00-00"
    monkeypatch.setattr(capture_storage, "datetime",
                        SimpleNamespace(now=lambda: SimpleNamespace(strftime=lambda _fmt: stamp)))
    tails = (f"{n:06x}" + "0" * 26 for n in range(1, 100))
    monkeypatch.setattr(capture_storage, "uuid",
                        SimpleNamespace(uuid4=lambda: SimpleNamespace(hex=next(tails))))
    existing = folder / f"{stamp}_region_000001.png"
    existing.write_bytes(b"original")

    path = capture_storage.save_image(image(), "region")

    assert existing.read_bytes() == b"original"
    assert path is not None and path != existing and path.read_bytes().startswith(b"\x89PNG")
    assert sorted(p.name for p in folder.iterdir()) == sorted([existing.name, path.name])


def test_failed_save_leaves_no_empty_file(monkeypatch, tmp_path):
    folder = tmp_path / "captures"
    folder.mkdir()
    monkeypatch.setattr(capture_storage, "captures_dir", lambda: folder)

    class Broken:
        def isNull(self):
            return False

        def save(self, _path, _fmt):
            return False

    assert capture_storage.save_image(Broken(), "region") is None
    assert list(folder.iterdir()) == []


def test_capture_kind_cannot_leave_the_folder(monkeypatch, tmp_path):
    folder = tmp_path / "captures"
    folder.mkdir()
    monkeypatch.setattr(capture_storage, "captures_dir", lambda: folder)
    path = capture_storage.save_image(image(), kind="..\\..\\evil")
    assert path is not None and path.parent == folder and ".." not in path.name and path.suffix == ".png"


def test_update_metadata_only_comes_from_the_official_https_address():
    with pytest.raises(ValueError):
        update_check.fetch_version_json("http://raw.githubusercontent.com/gyqls051-arch/ssakssak-capture/main/version.json")
    with pytest.raises(ValueError):
        update_check.fetch_version_json("https://evil.example/gyqls051-arch/ssakssak-capture/main/version.json")
    with pytest.raises(ValueError):
        update_check.fetch_version_json("https://raw.githubusercontent.com/gyqls051-arch/ssakssak-capture/../x/version.json")
    with pytest.raises(ValueError):
        update_check._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://evil.example/x")
    assert update_check._is_safe_http_url("https://github.com/gyqls051-arch/ssakssak-capture/releases/latest")
    assert not update_check._is_safe_http_url("https://github.com/someone/ssakssak-capture/releases/latest")


# --- 5. 시작할 때 무거운 모듈을 읽지 않는다 ---

def test_app_import_skips_optional_heavy_modules(tmp_path):
    env = {**os.environ, "USERPROFILE": str(tmp_path), "PYTHONPATH": str(ROOT),
           "QT_QPA_PLATFORM": "offscreen", "QT_QPA_FONTDIR": "C:/Windows/Fonts"}
    code = ("import sys, ssakkimchi.app; "
            "print(','.join(m for m in ('PIL', 'numpy', 'winsdk', 'ssakkimchi.scroll_capture', "
            "'ssakkimchi.ocr_engine') if m in sys.modules))")
    done = subprocess.run([sys.executable, "-B", "-c", code], env=env, capture_output=True, text=True,
                          timeout=60, cwd=str(ROOT))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "", done.stdout


def test_captures_dir_refuses_install_folder_and_per_user_programs(monkeypatch, tmp_path):
    from ssakkimchi import paths

    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    programs = tmp_path / "local" / "Programs"
    install = programs / "싹싹김치 캡처"
    inside = install / "_internal" / "Videos"
    inside.mkdir(parents=True)
    outside = tmp_path / "내 캡처"
    outside.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(paths.sys, "executable", str(install / "싹싹김치 캡처.exe"))
    for bad in (install, inside, programs, programs / "다른 앱"):
        assert paths.resolved_safe_path(bad) is None, bad
        assert settings.set_captures_dir(bad) is False, bad
    assert paths.resolved_safe_path(outside) == outside.resolve()
    assert settings.set_captures_dir(outside) is True
    assert settings.get_captures_dir() == outside.resolve()
