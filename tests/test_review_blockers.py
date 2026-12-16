"""독립 리뷰(2026-12-16)가 막은 항목. 공개 동작만 써서 옛 코드에서도 그대로 돌려 볼 수 있다."""
import importlib.util
import json
import os
import subprocess
import sys
import time
import winreg
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QMessageBox

from conftest import PRTSC, ROOT
from ssakkimchi import app as app_module
from ssakkimchi import exit_ad, recording, update_check
from ssakkimchi.app import SsakKimchiApp
from test_restart_state import home, launch, pump  # noqa: F401 (pytest fixture)

FFMPEG = ROOT / "bin" / "ffmpeg.exe"
REAL_POPEN = subprocess.Popen
needs_ffmpeg = pytest.mark.skipif(not FFMPEG.is_file(), reason="번들 ffmpeg 없음")


def ffmpeg(*args):
    return subprocess.run([str(FFMPEG), "-v", "error", "-nostdin", *map(str, args)], capture_output=True, text=True,
                          errors="replace")


def decoded_seconds(path):
    out = ffmpeg("-i", path, "-f", "null", "-progress", "pipe:1", "-").stdout
    times = [int(line.split("=")[1]) for line in out.splitlines()
             if line.startswith("out_time_us=") and line.split("=")[1].isdigit()]
    return times[-1] / 1e6 if times else 0.0


def run_python(code, *args, env, **kwargs):
    return REAL_POPEN([sys.executable, "-B", "-c", code, str(ROOT), *map(str, args)], env=env, **kwargs)


def child_env(tmp_path):
    return {**os.environ, "USERPROFILE": str(tmp_path), "TEMP": str(tmp_path), "TMP": str(tmp_path),
            "PYTHONPATH": str(ROOT), "QT_QPA_PLATFORM": "offscreen"}


# 화면 대신 시험 영상을 녹화하게 한다. 나머지는 진짜 경로다.
FAKE_SCREEN = '''
import subprocess, sys
from ssakkimchi import recording
real = subprocess.Popen
def popen(cmd, **kw):
    if "gdigrab" in cmd:
        a, b = cmd.index("-f"), cmd.index("-i") + 2
        cmd = [*cmd[:a], "-re", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30", *cmd[b:]]
    return real(cmd, **kw)
recording.subprocess.Popen = popen
recording.available_encoders = lambda: ("mpeg4",)
'''


@pytest.fixture
def recorder(monkeypatch, tmp_path, qapp):
    captures = tmp_path / "captures"
    captures.mkdir()
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    monkeypatch.setattr(recording, "available_encoders", lambda: ("mpeg4",))
    monkeypatch.setattr(recording, "captures_dir", lambda: captures)
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))

    def popen(cmd, **kwargs):
        if "gdigrab" in cmd:
            a, b = cmd.index("-f"), cmd.index("-i") + 2
            cmd = [*cmd[:a], "-re", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30", *cmd[b:]]
        return REAL_POPEN(cmd, **kwargs)

    monkeypatch.setattr(recording.subprocess, "Popen", popen)
    item = recording.RecordingController()
    item.events, item.captures = [], captures
    item.finished.connect(lambda path, kind: item.events.append(("finished", path)))
    item.failed.connect(lambda message, kept: item.events.append(("failed", kept)))
    yield item
    item.cancel()


def record(item, qapp, mode="gif", seconds=1.2):
    assert item.start(recording.RecordRegion(0, 0, 320, 240), mode=mode) is None
    time.sleep(seconds)
    item.stop()
    assert pump(qapp, lambda: item.events, 30)
    return item.events[0]


# --- 1. 이름이 비슷한 사용자 파일 ---

def test_1_user_files_with_similar_names_survive_start(launch, home, monkeypatch, tmp_path, qapp):  # noqa: F811
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    work = tmp_path / "ssakkimchi_recording"
    mine = {}
    for folder in (home / "captures", work):
        folder.mkdir(parents=True)
        for name in ("my_rec_tmp_family.gif", "my_rec_tmp_family.mp4", "rec_tmp_x.palette.png",
                     "note_rec_tmp_.part", "2026-01-01_10-00-00_rec_tmp_gif.mp4",
                     "2026-01-01_10-00-00_record.mp4"):
            (folder / name).write_bytes(name.encode())
            mine[folder / name] = name.encode()
    launch()
    pump(qapp, seconds=1.5)
    assert {p: p.read_bytes() for p in mine if p.exists()} == mine


# --- 2. 잘린 원본 ---

@needs_ffmpeg
def test_2_half_of_a_video_is_never_the_reason_to_delete_it(recorder, monkeypatch, tmp_path, qapp):
    whole, half = tmp_path / "whole.mp4", None
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:r=30", "-t", "4", "-c:v", "mpeg4",
           "-movflags", "+faststart", whole)
    half = whole.read_bytes()[:whole.stat().st_size // 2]
    real = recorder._after_ffmpeg_stop

    def cut():
        recorder._mp4_path.write_bytes(half)
        real()

    monkeypatch.setattr(recorder, "_after_ffmpeg_stop", cut)
    record(recorder, qapp)
    assert [p for p in recorder.captures.iterdir() if p.read_bytes() == half]


@needs_ffmpeg
def test_2_cut_video_is_not_called_recovered(recorder, tmp_path, qapp):
    """끝까지 읽히지 않는 영상을 온전하다고 하지 않는다."""
    whole = tmp_path / "whole.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:r=30", "-t", "4", "-c:v", "mpeg4",
           "-movflags", "+faststart", whole)
    cut = tmp_path / "cut.mp4"
    cut.write_bytes(whole.read_bytes()[:whole.stat().st_size // 2])
    assert recording._video_state(whole) == "whole"
    assert recording._video_state(cut) == "partial"
    cut.write_bytes(whole.read_bytes()[:200])
    assert recording._video_state(cut) == "damaged"


# --- 3. 같은 이름의 사용자 GIF ---

@needs_ffmpeg
@pytest.mark.parametrize("mode", ["gif", "mp4"])
def test_3_file_made_while_recording_is_not_overwritten(recorder, qapp, mode):
    now, mine = datetime.now(), {}
    assert recorder.start(recording.RecordRegion(0, 0, 320, 240), mode=mode) is None
    for second in range(-1, 40):
        stamp = (now + timedelta(seconds=second)).strftime("%Y-%m-%d_%H-%M-%S")
        path = recorder.captures / f"{stamp}_record.gif"
        path.write_bytes(b"mine")
        mine[path] = b"mine"
    time.sleep(1.2)
    recorder.stop()
    assert pump(qapp, lambda: recorder.events, 30)
    kind, path = recorder.events[0]
    assert kind == "finished" and path not in mine
    assert {p: p.read_bytes() for p in mine} == mine


# --- 4. 녹화 중 강제 종료 ---

@needs_ffmpeg
@pytest.mark.parametrize("mode", ["mp4", "gif"])
@pytest.mark.parametrize("folder", ["captures", "캡처"])
def test_4_killed_recording_opens_and_is_reported(launch, monkeypatch, tmp_path, qapp, mode, folder):  # noqa: F811
    captures = tmp_path / folder
    captures.mkdir()
    code = "import sys; sys.path.insert(0, sys.argv[1])\n" + FAKE_SCREEN + '''
from pathlib import Path
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
recording.find_ffmpeg = lambda: sys.argv[2]
recording.captures_dir = lambda: Path(sys.argv[3])
item = recording.RecordingController()
print(item.start(recording.RecordRegion(0, 0, 320, 240), mode=sys.argv[4]), flush=True)
app.exec()
'''
    child = run_python(code, FFMPEG, captures, mode, env=child_env(tmp_path), stdout=subprocess.PIPE, text=True)
    assert child.stdout.readline().strip() == "None"
    time.sleep(5)
    child.kill()
    child.wait()
    time.sleep(.7)
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    monkeypatch.setattr(recording, "captures_dir", lambda: captures)
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    app = launch()
    assert pump(qapp, lambda: app.toasts, 20)
    video, = captures.glob("*.mp4")
    assert video.name in app.toasts[-1] and str(captures) in app.toasts[-1]
    assert decoded_seconds(video) >= 3
    # 조각 파일은 Windows 앱에서 첫 1초만 보이므로 보통 MP4로 바뀌어 있어야 한다
    assert b"moof" not in video.read_bytes()
    assert [p for p in captures.iterdir() if p != video] == []


def test_4_long_recording_still_finishes_quickly():
    """멈출 때 전체를 다시 쓰지 않는 방식인지 (2.8GB 실측 0.5초)."""
    from ssakkimchi.ffmpeg_runtime import crash_safe_args
    args = crash_safe_args(str(FFMPEG))
    assert "+hybrid_fragmented" in args and not any("faststart" in a for a in args)


@needs_ffmpeg
def test_4_failed_repack_keeps_the_original(recorder, monkeypatch, tmp_path):
    """다시 묶은 파일의 길이가 다르면 버리고 원래 파일을 남긴다."""
    from ssakkimchi import recording_journal as journal
    recorder._open_session("mp4", recorder.captures, recorder.captures)
    source = recorder._mp4_path
    ffmpeg("-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30", "-t", "3", "-c:v", "mpeg4",
           "-movflags", "+frag_keyframe+empty_moov+default_base_moof", source)
    before, real = source.read_bytes(), recording._run_check

    def short(*args):
        return real(*args[:-1], "-t", "1", args[-1]) if "copy" in args else real(*args)

    monkeypatch.setattr(recording, "_run_check", short)
    assert recording.recover_sessions(journal.load()) [0][1] == "partial"
    left, = recorder.captures.iterdir()
    assert left.read_bytes() == before


# --- 5. 두 앱이 동시에 켜짐 ---

def test_5_only_one_of_two_simultaneous_starts_goes_on(tmp_path):
    code = '''
import sys, time
sys.path.insert(0, sys.argv[1])
import main
from ssakkimchi import single_instance
from PySide6.QtCore import QTimer, QObject
single_instance.INSTANCE_KEY = sys.argv[2]
class Fake(QObject):
    def __init__(self):
        super().__init__(); time.sleep(1.5); self._recorder = self
    def cancel(self): pass
    def _restore_prtsc_on_exit(self): pass
    def bring_to_front(self): print("FRONT", flush=True)
    def start(self):
        print("STARTED", flush=True)
        QTimer.singleShot(5000, main.QApplication.quit)
main.SsakKimchiApp = Fake
main.main()
'''
    key = f"SSAK_TEST_{os.getpid()}_{time.time_ns()}"
    pair = [run_python(code, key, env=child_env(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for _ in range(2)]
    outs = [p.communicate(timeout=60) for p in pair]
    assert sum("STARTED" in out for out, _ in outs) == 1, outs
    assert sum("FRONT" in out for out, _ in outs) == 1, outs  # 먼저 켜진 앱이 앞으로 나온다
    again = run_python(code, key, env=child_env(tmp_path), stdout=subprocess.PIPE, text=True)
    assert "STARTED" in again.communicate(timeout=60)[0]  # 꺼진 뒤에는 다시 켜진다


# --- 7. 자동 확인을 끄면 배너도 접속하지 않음 ---

@pytest.fixture
def promo(monkeypatch):
    requests = []
    monkeypatch.setattr(exit_ad, "fetch_remote_banner", lambda *a: requests.append(a))
    return requests


def test_7_promo_is_not_requested_when_switched_off(launch, home, monkeypatch, promo):  # noqa: F811
    home.mkdir(parents=True)
    update_check.set_auto_check_enabled(home / "update_prefs.json", False)
    checks = []
    monkeypatch.setattr(app_module, "check_for_update", lambda *a, **k: checks.append(a))
    monkeypatch.setattr(exit_ad, "fetch_remote_banner", lambda *a: promo.append(a))
    launch()
    assert promo == [] and len(checks) == 1


def test_7_promo_is_requested_when_on(launch, monkeypatch, promo):  # noqa: F811
    monkeypatch.setattr(exit_ad, "fetch_remote_banner", lambda *a: promo.append(a))
    launch()
    assert len(promo) == 1


def test_7_switching_off_goes_back_to_the_bundled_banner(launch, home, monkeypatch, tmp_path):  # noqa: F811
    from test_restart_state import REAL_SHOW_EXIT_AD
    remote = tmp_path / "remote.png"
    picture = QImage(90, 30, QImage.Format_RGB32)
    picture.fill(0xFF0000)
    picture.save(str(remote))
    app = launch()
    monkeypatch.setattr(exit_ad, "_remote_banner", {"enabled": True, "title": "원격 제목"})
    monkeypatch.setattr(exit_ad, "_remote_image_path", remote)
    home.mkdir(parents=True, exist_ok=True)
    update_check.set_auto_check_enabled(home / "update_prefs.json", False)
    shown = []
    monkeypatch.setattr(exit_ad.ExitAdDialog, "exec",
                        lambda self: shown.append((self.windowTitle(), exit_ad._load_ad_image().width())))
    REAL_SHOW_EXIT_AD(app)
    assert shown == [(exit_ad.BANNER_WINDOW_TITLE, 720)]


# --- 8. PrtSc 원래 값 (가짜 레지스트리) ---

def saved_state(home, original):
    home.mkdir(parents=True, exist_ok=True)
    (home / "palette.json").write_text(json.dumps({"settings": {"prtsc_original": original}}), encoding="utf-8")


@pytest.mark.parametrize("original", [
    {"value": "1"}, {"value": 7.5}, {"value": True}, {"value": -3}, {"value": [1]}, {}, {"value": None}, "1", 5],
    ids=str)
def test_8_unknown_original_never_changes_windows(launch, home, monkeypatch, original):  # noqa: F811
    saved_state(home, original)
    PRTSC["value"] = 0
    touched = []
    monkeypatch.setattr(app_module, "restore_snipping_route", lambda v: touched.append(v) or True)
    app = launch()
    app.quit()
    assert touched == [] and PRTSC["value"] == 0


def test_8_prtsc_is_left_alone_when_the_original_cannot_be_saved(launch, monkeypatch):  # noqa: F811
    PRTSC["value"] = 1
    app = launch()
    monkeypatch.setattr(app_module, "save_data", lambda _d: (_ for _ in ()).throw(OSError("disk full")))
    app.take_over_prtsc_key()
    assert PRTSC["value"] == 1
    assert "<print_screen>" not in app._current_hotkey_bindings().values()
    app.quit()
    assert PRTSC["value"] == 1


class FakeWinreg:
    """레지스트리 흉내. 실제 값은 읽지도 쓰지도 않는다."""
    HKEY_CURRENT_USER = KEY_READ = KEY_SET_VALUE = 1
    REG_DWORD, REG_SZ = winreg.REG_DWORD, winreg.REG_SZ

    def __init__(self, data=None, error=None):
        self.data, self.error, self.deleted = data, error, []

    def OpenKey(self, *_a):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def QueryValueEx(self, *_a):
        if self.error:
            raise self.error
        if self.data is None:
            raise FileNotFoundError
        return self.data

    def SetValueEx(self, _k, _n, _r, kind, value):
        self.data = (value, kind)

    def DeleteValue(self, *_a):
        self.deleted.append(1)
        self.data = None


def system_integration_with(registry):
    spec = importlib.util.spec_from_file_location("si_copy", ROOT / "ssakkimchi" / "system_integration.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.winreg = registry
    return module


@pytest.mark.parametrize("registry", [
    FakeWinreg((1, winreg.REG_DWORD), PermissionError("denied")), FakeWinreg(("예전 값", winreg.REG_SZ))], ids=["denied", "type"])
def test_8_unreadable_registry_is_not_taken_as_absent(launch, monkeypatch, registry):  # noqa: F811
    """읽지 못한 것을 '원래 없던 값'으로 보면 종료할 때 사용자의 값을 지운다."""
    module = system_integration_with(registry)
    before = registry.data
    for name in ("read_snipping_route_raw", "disable_snipping_route", "restore_snipping_route"):
        monkeypatch.setattr(app_module, name, getattr(module, name))
    app = launch()
    app.take_over_prtsc_key()
    registry.error = None
    app.quit()
    assert registry.data == before and registry.deleted == []


@pytest.mark.parametrize("original", [None, (0, winreg.REG_DWORD), (1, winreg.REG_DWORD)], ids=["absent", "0", "1"])
def test_8_known_original_comes_back_after_a_crash(launch, monkeypatch, original):  # noqa: F811
    registry = FakeWinreg(original)
    module = system_integration_with(registry)
    for name in ("read_snipping_route_raw", "disable_snipping_route", "restore_snipping_route"):
        monkeypatch.setattr(app_module, name, getattr(module, name))
    app = launch()
    app.take_over_prtsc_key()
    assert registry.data == (0, winreg.REG_DWORD)
    app._prtsc_restored = True  # 강제 종료
    launch().quit()
    assert registry.data == original


# --- 9. 멈춘 작업과 종료 ---

@needs_ffmpeg
def test_9_quit_does_not_wait_for_a_stuck_conversion(recorder, monkeypatch, qapp):
    monkeypatch.setattr(recording._GifConvertWorker, "run", lambda self: time.sleep(9))
    assert recorder.start(recording.RecordRegion(0, 0, 320, 240), mode="gif") is None
    time.sleep(1)
    recorder.stop()
    assert pump(qapp, lambda: recorder._gif_worker is not None, 20)
    worker, source = recorder._gif_worker, recorder._mp4_path
    begin = time.monotonic()
    recorder.cancel()
    waited = time.monotonic() - begin
    worker.wait()
    assert waited < 6 and source.exists()


STUCK = {
    "gif": '''
from pathlib import Path
from ssakkimchi import recording
recording._GifConvertWorker.run = lambda self: time.sleep(20)
item = recording.RecordingController()
video = Path(sys.argv[2]) / "a.mp4"; video.write_bytes(b"x")
item._mode, item._mp4_path, item._gif_path = "gif", video, video.with_suffix(".gif")
recording.find_ffmpeg = lambda: "ffmpeg"
item._after_ffmpeg_stop()
''',
    "scroll": '''
from PySide6.QtCore import QRect
from PIL import Image
from ssakkimchi import scroll_capture
scroll_capture.stitch_frames = lambda *a, **k: time.sleep(20)
scroll_capture.Toast.show_text = lambda *a, **k: None
item = scroll_capture.ScrollCaptureController(QRect(0, 0, 40, 40))
item._frames = [Image.new("RGB", (40, 40))] * 2
item.stop()
''',
    "ocr": '''
from PySide6.QtGui import QImage
from ssakkimchi import app as app_module
from ssakkimchi.ocr_engine import OcrWorker
OcrWorker.run = lambda self: time.sleep(20)
item = app_module.SsakKimchiApp.__new__(app_module.SsakKimchiApp)
item._ocr_worker = OcrWorker(QImage())
item._ocr_worker.start()
item.cancel = item._detach_ocr_worker
''',
}


@pytest.mark.parametrize("kind", list(STUCK))
def test_9_app_ends_cleanly_with_a_stuck_thread(tmp_path, kind):
    """멈춘 스레드가 있어도 앱이 죽거나(비정상 종료 코드) 매달리지 않고 끝난다."""
    code = '''
import sys, time, gc
sys.path.insert(0, sys.argv[1])
import main
from ssakkimchi import single_instance
from PySide6.QtCore import QTimer
single_instance.INSTANCE_KEY = sys.argv[3]
class Fake:
    _recorder = property(lambda self: self)
    def cancel(self): pass
    def _restore_prtsc_on_exit(self): pass
    def start(self): QTimer.singleShot(100, work)
def work():
    global item
    ns = dict(globals()); exec(sys.argv[4], ns); item = ns["item"]
    time.sleep(.3); item.cancel(); ns.clear(); item = None; gc.collect()
    print("ALIVE", flush=True)
    QTimer.singleShot(200, main.QApplication.quit)
main.SsakKimchiApp = Fake
main.main()
'''
    begin = time.monotonic()
    child = run_python(code, tmp_path, f"SSAK_TEST_{os.getpid()}_{time.time_ns()}", STUCK[kind],
                       env=child_env(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    out, err = child.communicate(timeout=60)
    assert "ALIVE" in out and child.returncode == 0, (child.returncode, err[-800:])
    assert time.monotonic() - begin < 15


def test_9_waiting_for_a_conversion_can_be_given_up(launch, monkeypatch):  # noqa: F811
    """GIF 변환이 끝나지 않아도 원본만 남기고 종료할 수 있다."""
    app = launch()

    class Converting:
        cancelled = 0

        def is_active(self):
            return True

        is_saving = is_converting = is_active

        def stop(self, *_a):
            pass

        hold_source = stop

        def cancel(self):
            Converting.cancelled += 1

    app._recorder = Converting()
    wanted = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: None)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: next(
        (b for b in self.buttons() if wanted[-1] in b.text()), self.buttons()[0]))
    wanted.append("저장하고 종료")
    app.quit()
    assert not app._quitting
    wanted.append("원본 영상만 남기고 종료")
    app.quit()
    assert app._quitting and Converting.cancelled == 1
