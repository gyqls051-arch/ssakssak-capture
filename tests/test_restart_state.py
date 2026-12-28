"""실행 → 핵심 작업 → 설정 변경 → 완전 종료 → 재실행 → 상태 유지 (임시 설정 폴더)."""
import json
import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QMessageBox

from conftest import PRTSC
from ssakkimchi import app as app_module
from ssakkimchi import exit_ad, hotkeys, safe_json, settings, storage
from ssakkimchi.app import SsakKimchiApp


REAL_SHOW_EXIT_AD = SsakKimchiApp._show_exit_ad


def pump(qapp, until=lambda: False, seconds=0.4):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(.005)
    return until()


class Listener:
    """전역 키 감시를 실제로 켜지 않는다."""
    def __init__(self, mapping, **_options):
        self.mapping = mapping

    def start(self):
        pass

    stop = start


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    PRTSC.update(value=None, fail=False)
    yield tmp_path / ".ssakkimchi"
    PRTSC.update(value=None, fail=False)


@pytest.fixture
def launch(home, monkeypatch, qapp):
    """앱을 새로 켠다. 네트워크 · 종료 배너 · 전역 키 · 실제 종료만 막고 나머지는 진짜다."""
    toasts = []
    monkeypatch.setattr(app_module.Toast, "show_text", lambda text, **_k: toasts.append(text))
    monkeypatch.setattr(app_module, "check_for_update", lambda *a, **k: None)
    monkeypatch.setattr(SsakKimchiApp, "_show_exit_ad", lambda self: None)
    monkeypatch.setattr(app_module.QApplication, "quit", lambda: None)
    monkeypatch.setattr(app_module, "reveal_in_explorer", lambda _p: None)
    monkeypatch.setattr(hotkeys._pkb, "GlobalHotKeys", Listener)
    apps = []

    def start():
        app = SsakKimchiApp()
        app.start()
        app.toasts = toasts
        apps.append(app)
        return app

    yield start
    for app in apps:
        app._recorder.cancel()
        app._dock.hide_all()
        app._preview.hide()
        app._panel.hide()
        app._color_overlay.hide()
        if app._guide_dialog is not None:
            app._guide_dialog.close()


def image():
    img = QImage(60, 40, QImage.Format_ARGB32)
    img.fill(0xFF336699)
    return img


def test_full_cycle_keeps_every_setting(launch, home, qapp):
    app = launch()
    app._on_region_captured(image())
    saved = list((home / "captures").glob("*_region_*.png"))
    assert len(saved) == 1 and saved[0].name in app._preview._meta.text()
    app._on_color_picked("#12ab34")
    app._data["settings"]["hotkeys"]["full"] = "<ctrl>+<page_up>"
    app.take_over_prtsc_key()
    assert PRTSC["value"] == 0
    app._dock.toggle_orientation()
    app._dock.move(app._dock.x() - 150, app._dock.y())
    app._dock._snap_to_nearest_edge()
    pump(qapp)
    app._dock.toggle_tuck()
    pump(qapp)
    before = app._dock.state()
    assert before["edge"] == "top" and before["tucked"] and before["offset"] != 0.5
    place = app._dock.pos()
    app.quit()
    assert PRTSC["value"] is None  # 종료하면 Windows 값은 원래대로

    again = launch()
    assert again._dock.state() == before and again._dock.pos() == place
    assert again._dock.is_tucked() and again._dock._strip.isVisible() and not again._dock.isVisible()
    assert again._data["palette"] == ["#12AB34"]
    assert again._data["settings"]["hotkeys"]["full"] == "<ctrl>+<page_up>"
    assert "<print_screen>" in again._hotkeys._listener.mapping
    assert PRTSC["value"] == 0  # 다시 켜면 다시 적용
    again.quit()
    assert PRTSC["value"] is None
    assert not list(home.glob("*.tmp"))


@pytest.mark.parametrize("edge", ["left", "right", "top", "bottom"])
def test_dock_returns_to_each_edge(launch, edge, qapp):
    app = launch()
    app._dock.restore_state({"edge": edge, "offset": 0.2, "tucked": False, "screen": {}})
    app._save_dock_state()
    place, size = app._dock.pos(), app._dock.size()
    app.quit()
    again = launch()
    assert (again._dock.edge(), again._dock.pos(), again._dock.size()) == (edge, place, size)
    assert again._dock.isVisible()


def test_dragging_to_the_top_centres_the_dock(launch, qapp):
    """보이는 도크를 위쪽으로 끌면 방향이 바뀐 새 크기로 가운데에 놓이고, 그대로 저장된다."""
    dock = launch()._dock
    area = qapp.primaryScreen().availableGeometry()
    dock.move(area.center().x(), area.y())
    dock._snap_to_nearest_edge()
    assert dock.edge() == "top" and dock.width() > dock.height()
    assert abs(dock.geometry().center().x() - area.center().x()) <= 1
    assert dock.state()["offset"] == pytest.approx(0.5, abs=0.01)


def test_dock_from_a_missing_monitor_stays_on_screen(launch, home, qapp):
    home.mkdir(parents=True)
    (home / "palette.json").write_text(json.dumps({"settings": {"dock": {
        "edge": "left", "offset": 1.0, "tucked": False,
        "screen": {"name": "뽑은 모니터", "x": -1920, "y": 3000}}}}), encoding="utf-8")
    app = launch()
    assert qapp.primaryScreen().availableGeometry().contains(app._dock.geometry())
    assert app._dock.edge() == "left"


@pytest.mark.parametrize("raw", [
    b"", b"{\"palette\": [", b"[1, 2]", b"null", b"\xff\xfe\x00broken", b"[" * 100_000],
    ids=["empty", "cut", "list", "null", "binary", "deep"])
def test_corrupted_files_start_with_defaults(launch, home, raw):
    home.mkdir(parents=True)
    for name in ("palette.json", "settings.json", "update_prefs.json"):
        (home / name).write_bytes(raw)
    app = launch()
    assert app._data == storage.default_data()
    assert settings.get_captures_dir() == home / "captures"
    assert (home / "palette.json.bad").read_bytes() == raw
    app._on_color_picked("#000000")
    assert storage.load_data()["palette"] == ["#000000"]


def test_bad_values_are_dropped_one_by_one(launch, home):
    home.mkdir(parents=True)
    (home / "palette.json").write_text(json.dumps({
        "palette": ["#AABBCC", 3, "red", "#12"],
        "settings": {"hotkeys": {"full": 5, "ocr": "pgup"},
                     "dock": {"edge": "top", "offset": float("nan"), "tucked": "yes", "screen": 1}},
    }), encoding="utf-8")
    data = launch()._data
    assert data["palette"] == ["#AABBCC"]
    assert data["settings"]["hotkeys"]["full"] == "<alt>+2"
    assert data["settings"]["hotkeys"]["ocr"] == "<page_up>"
    assert data["settings"]["dock"] == {"edge": "top", "offset": 0.5, "tucked": False}


def test_interrupted_write_keeps_the_old_file(monkeypatch, tmp_path):
    path = tmp_path / "a.json"
    safe_json.write_json(path, {"v": 1})

    def fail(*_a):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        safe_json.write_json(path, {"v": 2})
    assert safe_json.read_json_dict(path) == {"v": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]


def test_save_failure_is_shown_and_app_goes_on(launch, monkeypatch):
    app = launch()
    monkeypatch.setattr(app_module, "save_data", lambda _d: (_ for _ in ()).throw(OSError()))
    app._on_color_picked("#010203")
    assert app._data["palette"] == ["#010203"]
    assert any("저장하지 못했습니다" in t for t in app.toasts)


# --- PrtSc ---

def test_prtsc_original_value_survives_a_crash(launch):
    PRTSC["value"] = 1
    app = launch()
    app.take_over_prtsc_key()
    app._prtsc_restored = True  # 강제 종료: 복원이 돌지 않았다
    assert PRTSC["value"] == 0
    again = launch()
    again.quit()
    assert PRTSC["value"] == 1


def test_prtsc_is_given_back_when_no_longer_used(launch):
    PRTSC["value"] = 1
    app = launch()
    app.take_over_prtsc_key()
    app._data["settings"]["hotkeys"]["region"] = "<alt>+1"
    app._sync_prtsc_route()
    assert PRTSC["value"] == 1 and "prtsc_original" not in app._data["settings"]


def test_prtsc_release_and_failed_change(launch):
    app = launch()
    PRTSC["fail"] = True
    app.take_over_prtsc_key()
    assert app._data["settings"]["hotkeys"]["region"] == "<alt>+1"
    assert "prtsc_original" not in app._data["settings"]
    PRTSC["fail"] = False
    app.take_over_prtsc_key()
    app.release_prtsc_key()
    assert PRTSC["value"] == 1 and app._data["settings"]["hotkeys"]["region"] == "<alt>+1"
    app.quit()
    assert PRTSC["value"] == 1
    launch()
    assert PRTSC["value"] == 1


def test_windows_setting_is_untouched_without_prtsc(launch):
    PRTSC["value"] = 1
    launch().quit()
    assert PRTSC["value"] == 1


# --- 도크 ---

def test_peeked_dock_hides_again_after_capture(launch, monkeypatch, qapp):
    app = launch()
    dock = app._dock
    monkeypatch.setattr("ssakkimchi.dock.QCursor.pos", staticmethod(lambda: QPoint(5, 5)))
    dock._leave_timer.setInterval(50)
    dock.toggle_tuck()
    pump(qapp)
    dock.peek()
    app._hide_dock_for_capture()
    app._restore_after_capture()
    assert dock.isVisible()
    assert pump(qapp, dock.is_tucked, 2)


@pytest.mark.parametrize("hide", ["_hide_dock", "toggle_dock", "_hide_dock_for_capture"])
def test_handle_is_hidden_with_the_dock(launch, qapp, hide):
    app = launch()
    app._dock.toggle_tuck()
    pump(qapp)
    assert app._dock._strip.isVisible()
    getattr(app, hide)()
    assert not app._dock._strip.isVisible() and not app._dock.isVisible()
    app._dock.show_anchored()
    pump(qapp)
    assert app._dock._strip.isVisible()


def test_handle_shown_while_fading_out_stays(launch, qapp):
    app = launch()
    strip = app._dock._strip
    strip.show_at(0, 0, 100)
    strip.hide_animated()
    strip.show_at(0, 0, 100)
    pump(qapp, seconds=0.5)
    assert strip.isVisible()


@pytest.mark.parametrize("action", ["start_region_capture", "_on_dock_tucked"])
def test_color_pick_is_switched_off_by_other_work(launch, qapp, monkeypatch, action):
    app = launch()
    monkeypatch.setattr(app, "_begin_shared_overlay", lambda _m: None)
    monkeypatch.setattr(app._color_overlay, "begin", lambda: pytest.fail("overlay reopened"))
    app.start_color_pick()
    getattr(app, action)()
    pump(qapp, seconds=0.2)
    assert not app._color_active and not app._dock._auto_tuck_paused
    assert not app._dock._buttons["color"].isChecked()


# --- 저장 실패 안내 ---

def test_unwritable_folder_is_reported(launch, monkeypatch, tmp_path):
    app = launch()
    blocked = tmp_path / "blocked"
    blocked.write_text("파일이라 폴더를 만들 수 없음", encoding="utf-8")
    settings.set_captures_dir(blocked / "shots")
    app._on_region_captured(image())
    text = app._preview._meta.text()
    assert "지정한 폴더를 쓸 수 없어" in text and str(settings.default_captures_dir()) in text
    monkeypatch.setattr("ssakkimchi.capture_storage.captures_dir",
                        lambda: (_ for _ in ()).throw(OSError()))
    app._on_region_captured(image())
    assert "파일로 저장하지 못했습니다" in app._preview._title.text()
    assert "저장 폴더와 남은 용량" in app._preview._meta.text()


# --- 종료 배너 ---

def test_exit_banner_shows_once_after_the_app_is_put_away(launch, monkeypatch):
    app = launch()
    app._on_region_captured(image())
    shown = []

    class Banner:
        def exec(self):
            shown.append((app._dock.is_shown(), app._record_pill.isVisible()))

    monkeypatch.setattr(exit_ad, "ExitAdDialog", Banner)
    monkeypatch.setattr(SsakKimchiApp, "_show_exit_ad", REAL_SHOW_EXIT_AD)
    app.quit()
    app.quit()
    assert shown == [(False, False)]


# --- 녹화 중 종료 ---

class FakeRecorder:
    earlier_videos = broken_videos = unfinished_videos = []

    def __init__(self):
        self.active, self.saving, self.stops, self.cancelled = True, False, 0, 0

    def is_active(self):
        return self.active

    def is_saving(self):
        return self.saving

    def is_converting(self):
        return False

    def stop(self):
        self.stops += 1

    def cancel(self):
        self.cancelled += 1

    def hold_source(self, hold):
        pass


@pytest.fixture
def recording_app(launch, monkeypatch):
    app = launch()
    app._recorder = FakeRecorder()
    asked = []

    def answer(index):
        monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self))
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self.buttons()[index])

    app.answer, app.asked = answer, asked
    return app


def choose(monkeypatch, text):
    monkeypatch.setattr(QMessageBox, "clickedButton",
                        lambda self: next(b for b in self.buttons() if b.text() == text))


def test_quit_while_recording_can_go_on_recording(recording_app, monkeypatch):
    app = recording_app
    app.answer(0)
    choose(monkeypatch, "계속 녹화")
    app.quit()
    assert len(app.asked) == 1 and not app._quitting
    assert (app._recorder.stops, app._recorder.cancelled) == (0, 0)


@pytest.mark.parametrize("saving", [False, True])
def test_quit_waits_until_the_recording_is_saved(recording_app, monkeypatch, tmp_path, saving):
    app = recording_app
    app._recorder.saving = saving
    app.answer(0)
    choose(monkeypatch, "저장하고 종료")
    app.quit()
    app.quit()  # 저장하는 동안 다시 눌러도 또 묻지 않는다
    assert len(app.asked) == 1 and app._recorder.stops == 1 and not app._quitting
    app._recorder.active = False
    app._on_recording_finished(tmp_path / "record.mp4", "mp4")
    assert app._quitting


def test_failed_save_does_not_close_silently(recording_app, monkeypatch):
    app = recording_app
    app.answer(0)
    choose(monkeypatch, "저장하고 종료")
    app.quit()
    app._recorder.active = False
    app._on_recording_failed("저장 실패")
    assert not app._quitting and "종료하지 않았습니다" in app.toasts[-1]
    app.quit()
    assert app._quitting
