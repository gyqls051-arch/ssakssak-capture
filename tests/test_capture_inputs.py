"""단축키 이름, 스크롤 캡처 입력, 배율이 다른 모니터 좌표, 녹화 마무리."""
import subprocess
import threading
import time

import pytest
from PIL import Image
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QMessageBox

from conftest import ROOT
from ssakkimchi import coords, hotkeys, recording, scroll_capture
from ssakkimchi.hotkey_dialog import HotkeyDialog


def qt_name(key, modifiers=Qt.NoModifier):
    return QKeySequence(int(key) | modifiers.value).toString(QKeySequence.PortableText)


@pytest.mark.parametrize("sequence,expected", [
    (qt_name(Qt.Key_PageUp), "<page_up>"),
    (qt_name(Qt.Key_PageDown), "<page_down>"),
    (qt_name(Qt.Key_Insert), "<insert>"),
    (qt_name(Qt.Key_Delete), "<delete>"),
    (qt_name(Qt.Key_F13), "<f13>"),
    (qt_name(Qt.Key_Print), "<print_screen>"),
    (qt_name(Qt.Key_A, Qt.MetaModifier), "<cmd>+a"),
    (qt_name(Qt.Key_Plus, Qt.ControlModifier), "<ctrl>++"),
    (qt_name(Qt.Key_Backtab, Qt.ShiftModifier), "<shift>+<tab>"),
    (qt_name(Qt.Key_1, Qt.AltModifier), "<alt>+1"),
])
def test_keys_become_registrable_and_come_back(sequence, expected):
    combo = hotkeys.qt_to_pynput(sequence)
    assert combo == expected
    assert hotkeys.is_registrable(combo)
    assert hotkeys.normalize_combo(combo) == combo
    assert hotkeys.qt_to_pynput(QKeySequence(hotkeys.pynput_to_qt(combo)).toString(
        QKeySequence.PortableText)) == combo


@pytest.mark.parametrize("old,new", [("pgup", "<page_up>"), ("<pageup>", "<page_up>"), ("ins", "<insert>"),
                                     ("del", "<delete>"), ("<meta>+a", "<cmd>+a"), ("f13", "<f13>")])
def test_names_saved_by_older_versions_are_repaired(old, new):
    assert hotkeys.normalize_combo(old) == new


@pytest.mark.parametrize("combo", ["", "<ctrl>", "<ctrl>+<shift>", "<nokey>", "<alt>+volume up"])
def test_unusable_combos_are_refused(combo):
    assert not hotkeys.is_registrable(combo)


def test_dialog_marks_the_bad_row_and_does_not_save(monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: warnings.append(self.informativeText()))
    dialog = HotkeyDialog({"region": "<alt>+1", "full": "<alt>+2"})
    dialog._rows["full"].edit.setKeySequence(QKeySequence(Qt.Key_VolumeUp))
    dialog._on_accept()
    assert dialog.result() != HotkeyDialog.Accepted
    assert "전체 캡처" in warnings[0]
    assert dialog._rows["full"].status.text() == "✗" and dialog._rows["region"].status.text() == ""


# --- 스크롤 캡처 ---

@pytest.fixture
def controller(monkeypatch, qapp):
    monkeypatch.setattr(scroll_capture.Toast, "show_text", lambda *a, **k: None)
    item = scroll_capture.ScrollCaptureController(QRect(0, 0, 40, 40))
    item.shot = Image.new("RGB", (40, 40), "white")
    monkeypatch.setattr(item, "_grab_frame", lambda: item.shot)
    item.reasons = []
    item.cancelled.connect(item.reasons.append)
    return item


def test_escape_from_the_key_thread_cancels(controller, qapp):
    key = scroll_capture._pkb.Key.esc
    thread = threading.Thread(target=controller._on_key_press, args=(key,))
    thread.start()
    thread.join()
    end = time.monotonic() + 1
    while not controller.reasons and time.monotonic() < end:
        qapp.processEvents()
    assert controller.reasons == ["스크롤 캡처 취소됨"]


def test_waits_for_the_first_scroll(controller, monkeypatch):
    stops = []
    monkeypatch.setattr(controller, "stop", lambda: stops.append(1))
    controller._frames.append(controller.shot)
    for _ in range(100):  # 18초 동안 읽기만 해도 끝나지 않는다
        controller._tick()
    assert stops == []
    controller.shot = Image.new("RGB", (40, 40), "black")
    for _ in range(scroll_capture.IDLE_FRAMES_TO_STOP + 1):
        controller._tick()
    assert stops == [1]


# --- 배율이 다른 보조 모니터 ---

class FakeScreen:
    def __init__(self, geometry, ratio):
        self._g, self._r = geometry, ratio

    def geometry(self):
        return QRect(self._g)

    def devicePixelRatio(self):
        return self._r


@pytest.fixture
def second_monitor(monkeypatch):
    # 주 모니터 1920×1080 100%, 오른쪽 보조 모니터 2560×1440 150%
    screen = FakeScreen(QRect(1920, 0, 1707, 960), 1.5)
    monkeypatch.setattr(coords, "_physical_rect_for",
                        lambda s: QRect(1920, 0, 2560, 1440) if s is screen else None)
    return screen


def test_recording_region_on_scaled_second_monitor(second_monitor):
    region = recording.RecordRegion.from_qrect(QRect(2020, 100, 400, 300), second_monitor)
    assert region == recording.RecordRegion(1920 + 150, 150, 600, 450)


def test_recording_region_never_leaves_the_monitor(second_monitor):
    r = recording.RecordRegion.from_qrect(QRect(1920, 0, 1707, 960), second_monitor)
    assert (r.x, r.y, r.width, r.height) == (1920, 0, 2560, 1440)


def test_scroll_region_on_scaled_second_monitor(second_monitor, qapp):
    item = scroll_capture.ScrollCaptureController(QRect(2020, 100, 400, 300), second_monitor)
    assert item._mss_region == {"left": 2070, "top": 150, "width": 600, "height": 450}


# --- 녹화 마무리 ---

def test_recording_is_not_rewritten_at_stop(monkeypatch, tmp_path):
    """faststart는 정지할 때 파일 전체를 다시 써서 긴 녹화가 제한 시간에 잘렸다."""
    used = []

    class Process:
        pid = 0

    monkeypatch.setattr(recording, "_job_assign_pid", lambda _p: None)
    monkeypatch.setattr(recording, "crash_safe_args", lambda _f: ("-movflags", "+hybrid_fragmented"))
    monkeypatch.setattr(recording.subprocess, "Popen", lambda cmd, **_k: used.append(cmd) or Process())
    item = recording.RecordingController()
    item._region, item._mp4_path = recording.RecordRegion(0, 0, 64, 64), tmp_path / "a.mp4"
    assert item._launch("ffmpeg", "mpeg4") is None
    assert not any("faststart" in part for part in used[0])


@pytest.mark.skipif(not (ROOT / "bin" / "ffmpeg.exe").is_file(), reason="번들 ffmpeg 없음")
@pytest.mark.parametrize("mode", ["mp4", "gif"])
def test_stop_saves_a_playable_file(monkeypatch, tmp_path, qapp, mode):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    # 실제 ffmpeg로 정지 · 저장까지. 화면 대신 시험 영상을 넣는다.
    ffmpeg = str(ROOT / "bin" / "ffmpeg.exe")
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: ffmpeg)
    monkeypatch.setattr(recording, "available_encoders", lambda: ("mpeg4",))
    monkeypatch.setattr(recording, "captures_dir", lambda: tmp_path / "캡처")
    (tmp_path / "캡처").mkdir()
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    real = subprocess.Popen

    def popen(cmd, **kwargs):
        if "gdigrab" in cmd:
            start, end = cmd.index("-f"), cmd.index("-i") + 2
            cmd = [*cmd[:start], "-re", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30", *cmd[end:]]
        return real(cmd, **kwargs)

    monkeypatch.setattr(recording.subprocess, "Popen", popen)
    item, done, failed = recording.RecordingController(), [], []
    item.finished.connect(lambda path, kind: done.append((path, kind)))
    item.failed.connect(lambda message, _kept: failed.append(message))
    assert item.start(recording.RecordRegion(0, 0, 320, 240), mode=mode) is None
    time.sleep(1.2)
    item.stop()
    assert item.is_saving()
    end = time.monotonic() + 20
    while not (done or failed) and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(.01)
    assert failed == []
    path, kind = done[0]
    assert kind == mode and path.parent == tmp_path / "캡처"
    assert recording._recording_is_readable(path)
    assert not item.is_active()
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    assert list(recording._workspace().iterdir()) == []
