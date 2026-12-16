"""재검토(2026-12-16)에서 나온 문제. 어느 단계가 실패하거나 꺼져도 열 수 있는 영상이 하나는 남는다."""
import errno
import json
import os
import re
import shutil
import subprocess
import time

import pytest
from PIL import Image
from PySide6.QtCore import QRect
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QMessageBox

from ssakkimchi import recording, safe_json, scroll_capture, single_instance
from ssakkimchi import recording_journal as journal
from test_keep_recordings import FFMPEG, clip, names, rec  # noqa: F401 (pytest fixture)
from test_restart_state import home, launch, pump  # noqa: F401 (pytest fixture)
from test_review_blockers import child_env, run_python

pytestmark = pytest.mark.skipif(not FFMPEG.is_file(), reason="번들 ffmpeg 없음")


class Killed(BaseException):
    """앱이 그 순간 꺼진 것처럼, 뒤의 어떤 처리도 하지 않는다."""


class Faults:
    """파일을 바꾸는 모든 동작에 번호를 매기고, 정한 번호에서 실패시킨다."""

    def __init__(self, monkeypatch, at, sticky=False, error=None):
        self.count, self.at, self.sticky = 0, at, sticky
        self.error = error or OSError(errno.EIO, "injected")
        for owner, name in ((os, "rename"), (os, "unlink"), (os, "replace"), (shutil, "copyfile")):
            monkeypatch.setattr(owner, name, self.wrap(getattr(owner, name)))

    @property
    def hit(self):
        return self.count >= self.at

    def wrap(self, real):
        def call(*args, **kwargs):
            self.count += 1
            if self.count == self.at or (self.sticky and self.count > self.at):
                raise self.error
            return real(*args, **kwargs)
        return call


def videos(*folders):
    return [p for folder in folders for p in folder.iterdir() if p.suffix in (".mp4", ".gif")]


def openable(item, data):
    """원본 그대로이거나, 끝까지 열리는 GIF."""
    return [p for p in videos(item.final, item.work)
            if (p.read_bytes() == data if p.suffix == ".mp4" else
                recording._readable_seconds(p) > .8 and p.read_bytes()[-1:] == b";")]


# --- 1. GIF로 바꾸는 단계의 실패 ---

def test_1_failed_rename_and_failed_journal_never_lose_both(rec, monkeypatch, clip):  # noqa: F811
    with monkeypatch.context() as m:
        real = recording._GifConvertWorker._convert

        def convert(self):
            result = real(self)
            m.setattr(os, "rename", lambda *_a: (_ for _ in ()).throw(PermissionError("locked")))
            m.setattr(journal, "write_json", lambda *_a: (_ for _ in ()).throw(OSError("disk full")))
            return result

        m.setattr(recording._GifConvertWorker, "_convert", convert)
        rec.run()
        assert openable(rec, clip)
    recording.recover_sessions(journal.load())
    assert openable(rec, clip)


@pytest.mark.parametrize("sticky", [False, True], ids=["once", "from_then_on"])
@pytest.mark.parametrize("at", range(1, 11))
def test_1_failure_at_any_step_leaves_a_video(rec, monkeypatch, clip, at, sticky):  # noqa: F811
    with monkeypatch.context() as m:
        Faults(m, at, sticky)
        rec.run()
        assert rec.done or rec.errors
        assert openable(rec, clip)
        told = rec.done[0] if rec.done else rec.errors[0][1]
        assert told.exists()
    recording.recover_sessions(journal.load())
    assert openable(rec, clip)


def test_1_gif_that_cannot_be_read_back_keeps_the_source(rec, monkeypatch, clip):  # noqa: F811
    """저장 폴더에 놓인 뒤 망가졌다면 원본을 지우지 않는다."""
    real = os.rename

    def rename(src, dst):
        real(src, dst)
        if str(dst).endswith(".gif"):
            with open(dst, "r+b") as f:
                f.truncate(os.path.getsize(dst) // 2)

    monkeypatch.setattr(os, "rename", rename)
    rec.run()
    assert [p for p in videos(rec.final) if p.read_bytes() == clip]


KILLED_CHILD = '''
import sys
sys.path.insert(0, sys.argv[1])
import os, shutil
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from ssakkimchi import recording
app = QCoreApplication([])
recording.find_ffmpeg = lambda: sys.argv[2]
final, work, clip, at = Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5]), int(sys.argv[6])
item = recording.RecordingController()
item._open_session("gif", work, final)
item._mp4_path.write_bytes(clip.read_bytes())
count = 0
def wrap(real):
    def call(*a, **k):
        global count
        count += 1
        if count == at: os._exit(77)
        return real(*a, **k)
    return call
for owner, name in ((os, "rename"), (os, "unlink"), (os, "replace"), (shutil, "copyfile")):
    setattr(owner, name, wrap(getattr(owner, name)))
item.finished.connect(lambda *_: app.quit())
item.failed.connect(lambda *_: app.quit())
item._after_ffmpeg_stop()
app.exec()
'''


@pytest.mark.parametrize("at", range(1, 10))
def test_1_kill_at_any_step_leaves_a_video(rec, tmp_path, clip, at):  # noqa: F811
    journal.drop(rec._session)
    rec._mp4_path.unlink()
    source = tmp_path / "source.mp4"
    source.write_bytes(clip)
    work = rec.work if rec.through_work else rec.final
    child = run_python(KILLED_CHILD, FFMPEG, rec.final, work, source, at, env=child_env(tmp_path))
    assert child.wait(60) in (0, 77)
    time.sleep(.3)
    assert openable(rec, clip)
    recording.recover_sessions(journal.load())
    assert openable(rec, clip)
    assert len({p.suffix for p in videos(rec.final)}) == len(videos(rec.final))  # 같은 영상 두 벌 없음


# --- 2. 종료할 때의 선택 ---

@pytest.fixture
def closing(rec, launch, monkeypatch, qapp):  # noqa: F811
    """종료를 묻는 창이 떠 있는 동안 GIF 변환이 끝난다. 누를 단추를 주면 종료를 시도한다."""
    journal.drop(rec._session)  # 켜질 때의 복구가 지금 녹화를 건드리지 않게
    app = launch()
    app._recorder.cancel()
    app._recorder = rec
    journal.save(rec._session)
    rec.finished.connect(app._on_recording_finished)
    rec.failed.connect(app._on_recording_failed)

    def quit_with(button):
        def answer(_box):
            worker = rec._gif_worker
            pump(qapp, lambda: worker.isFinished(), 20)
            pump(qapp, seconds=.5)

        monkeypatch.setattr(QMessageBox, "exec", answer)
        monkeypatch.setattr(QMessageBox, "clickedButton",
                            lambda self: next(b for b in self.buttons() if button in b.text()))
        rec._after_ffmpeg_stop()
        app.quit()
        pump(qapp, seconds=.3)
        return app

    return quit_with


def test_2_keep_only_the_source_is_obeyed(rec, closing, clip):  # noqa: F811
    app = closing("원본 영상만 남기고 종료")
    assert app._quitting
    # 이미 저장 폴더에 놓인 GIF는 다시 지우지 않으므로 함께 남는다
    assert [p for p in videos(rec.final, rec.work) if p.read_bytes() == clip]
    (path, state), = recording.recover_sessions(journal.load())
    assert state == "whole" and path.read_bytes() == clip


@pytest.mark.parametrize("button, quits", [("저장하고 종료", True), ("종료하지 않기", False)])
def test_2_other_answers_finish_the_gif(rec, closing, button, quits):  # noqa: F811
    app = closing(button)
    assert bool(app._quitting) == quits and not rec.is_active()
    left, = videos(rec.final, rec.work)
    assert left == rec.done[0] and left.suffix == ".gif" and left.parent == rec.final
    assert journal.load() == []


def test_2_conversion_ending_just_before_cancel_keeps_the_source(rec, qapp, clip):  # noqa: F811
    """다 됐다는 신호가 아직 도착하지 않았을 때 취소한다."""
    rec._after_ffmpeg_stop()
    rec._gif_worker.wait(20000)
    rec.cancel()
    pump(qapp, seconds=.5)
    assert [p for p in videos(rec.final, rec.work) if p.read_bytes() == clip] and rec.done == []


def test_2_stop_finishing_after_cancel_starts_nothing(rec, qapp, clip):  # noqa: F811
    rec._stopping = True
    rec.cancel()
    rec._on_async_stop_complete(True)
    assert rec._gif_worker is None and not rec.is_active()
    assert openable(rec, clip)


# --- 3. 1.0.7과 함께 켜짐 ---

def cleanup_of_1_0_7(captures, temp):
    """v1.0.7 recording.cleanup_stale_temp_files의 규칙 그대로."""
    for base in (captures, temp / "ssakkimchi_recording"):
        if base.exists():
            for pattern in ("*rec_tmp_*.mp4", "*.palette.png"):
                for path in base.glob(pattern):
                    path.unlink(missing_ok=True)


@pytest.mark.parametrize("mode", ["gif", "mp4"])
@pytest.mark.parametrize("folder", ["captures", "캡처"])
def test_3_old_version_starting_up_deletes_nothing_of_ours(monkeypatch, tmp_path, home, clip, qapp, mode, folder):  # noqa: F811
    captures = tmp_path / folder
    captures.mkdir()
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    item = recording.RecordingController()
    work = recording._ascii_workspace_if_needed(captures) or captures
    item._open_session(mode, work, captures)
    item._mp4_path.write_bytes(clip)
    made = [item._mp4_path]
    if mode == "gif":
        made.append(recording._GifConvertWorker)  # 이름은 진짜 변환이 정한다
        monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
        monkeypatch.setattr(recording._GifConvertWorker, "run", lambda self: None)
        item._after_ffmpeg_stop()
        made[1:] = [item._gif_worker._palette, item._gif_worker._gif]
        for path in made[1:]:
            path.write_bytes(b"x")
    cleanup_of_1_0_7(captures, tmp_path)
    assert all(p.exists() for p in made)
    assert all(p.parent != tmp_path / "ssakkimchi_recording" for p in made)
    item.cancel()


def test_3_old_version_sees_us_while_we_are_starting(tmp_path, monkeypatch):
    """1.0.7은 이 연결이 될 때만 켜지지 않는다. 앱을 만드는 동안에도 받아야 한다."""
    code = '''
import sys, time
sys.path.insert(0, sys.argv[1])
import main
from ssakkimchi import single_instance
from PySide6.QtCore import QTimer
single_instance.INSTANCE_KEY = sys.argv[2]
class Fake:
    def __init__(self):
        print("INIT", flush=True); time.sleep(4); self._recorder = self
    def cancel(self): pass
    def _restore_prtsc_on_exit(self): pass
    def bring_to_front(self): print("FRONT", flush=True)
    def start(self): QTimer.singleShot(1500, main.QApplication.quit)
main.SsakKimchiApp = Fake
main.main()
'''
    key = f"SSAK_TEST_{os.getpid()}_{time.time_ns()}"
    child = run_python(code, key, env=child_env(tmp_path), stdout=subprocess.PIPE, text=True)
    assert child.stdout.readline().strip() == "INIT"
    monkeypatch.setattr(single_instance, "INSTANCE_KEY", key)
    seen = single_instance.already_running()
    out, _ = child.communicate(timeout=30)
    assert seen and "FRONT" in out


# --- 4. 스크롤 캡처 한도 ---

@pytest.fixture
def scroll(launch, home, monkeypatch, qapp):  # noqa: F811
    noise = Image.effect_noise((160, 6000), 90).convert("RGB")

    class Screen:
        def close(self):
            pass

    def run(pages):
        """서로 다른 화면 pages장을 지나간 뒤 멈춘다."""
        shown = iter(range(10_000))
        monkeypatch.setattr(scroll_capture.mss, "mss", Screen)
        monkeypatch.setattr(scroll_capture, "_pkb", None)
        monkeypatch.setattr(scroll_capture.Toast, "show_text", lambda *_a, **_k: None)

        def grab(_self):
            top = min(next(shown), pages - 1) * 30
            return noise.crop((0, top, 160, top + 160))

        monkeypatch.setattr(scroll_capture.ScrollCaptureController, "_grab_frame", grab)
        app = launch()
        toasts = []
        from ssakkimchi import app as app_module
        monkeypatch.setattr(app_module.Toast, "show_text", lambda text, **_k: toasts.append(text))
        app._on_scroll_region_picked(QRect(0, 0, 160, 160), None)
        item = app._scroll_controller
        item._timer.stop()
        for _ in range(pages + 20):
            item._tick()
        assert pump(qapp, lambda: app._scroll_controller is None, 60)
        image, = (home / "captures").glob("*_scroll_*.png")
        return app, toasts, QImage(str(image)).height()

    return run


def test_4_reaching_the_limit_is_told(scroll):
    app, toasts, height = scroll(130)
    assert height == 160 + 119 * 30  # 찍은 데까지는 저장한다
    assert "끝까지 담지 못했습니다" in toasts[-1] and "120" in toasts[-1]
    assert "끝까지 담지 못함" in app._preview._title.text()


def test_4_exactly_the_limit_is_complete(scroll):
    app, toasts, height = scroll(120)
    assert height == 160 + 119 * 30
    assert not any("못" in t for t in toasts) and app._preview._title.text() == "스크롤 캡처 저장 완료"


# --- 5. recordings.json ---

ID = "1" * 32
ODD = [
    {"sessions": [{"id": int(ID), "files": [], "temps": ["C:\\x"]}]},
    {"sessions": [{"id": [1], "files": {}, "temps": None}]},
    {"sessions": {"a": 1}},
    {"sessions": [{"id": ID, "files": ["C:\\a\u0000b.mp4"], "temps": [f"C:\\\u0000\\rec_tmp_{ID}.gif"]}]},
    {"sessions": [{"id": ID, "files": [f"C:\\\u0000\\ssakrec_{ID}.mp4"], "temps": [f"C:\\\u0000\\ssakrec_{ID}.gif"]}]},
    {"sessions": [{"id": ID, "files": [f"C:\\\ud800\\ssakrec_{ID}.mp4"], "moved": 3}]},
    {"sessions": [{"id": ID, "files": [[["x"]]], "moved": {"a": [1], f"C:\\ssakrec_{ID}.mp4": "b"}}]},
    {"sessions": [None, 1, "x", [], {}]},
]


@pytest.mark.parametrize("data", ODD, ids=range(len(ODD)))
def test_5_odd_journal_never_stops_the_app(launch, home, monkeypatch, tmp_path, qapp, data):  # noqa: F811
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    home.mkdir(parents=True)
    (home / "recordings.json").write_text(json.dumps(data), encoding="utf-8")
    launch()
    assert recording.recover_sessions(journal.load()) == []
    session = journal.Session()
    journal.save(session)  # 이상한 기록 위에도 새로 적을 수 있다
    assert session.id in (home / "recordings.json").read_text(encoding="utf-8")


def test_5_listed_files_that_are_not_ours_are_left_alone(home, monkeypatch, tmp_path, clip):  # noqa: F811
    captures = tmp_path / "captures"
    captures.mkdir()
    monkeypatch.setattr(recording, "captures_dir", lambda: captures)
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    work = recording._workspace()
    mine = {tmp_path / "empty.mp4": b"", tmp_path / "video.mp4": clip, captures / "empty.gif": b"",
            captures / f"ssakrec_{'2' * 32}.mp4": b"", captures / f"rec_tmp_{ID}x.mp4": b""}
    for path, data in mine.items():
        path.write_bytes(data)
    home.mkdir(parents=True, exist_ok=True)
    (home / "recordings.json").write_text(json.dumps({"sessions": [
        {"id": ID, "files": [str(p) for p in mine], "temps": [str(p) for p in mine]}]}), encoding="utf-8")
    recording.recover_sessions(journal.load())
    assert {p: p.read_bytes() for p in mine if p.exists()} == mine and not work.exists()


@pytest.mark.parametrize("broken", ["corrupted", "missing", "unwritable"])
def test_5_source_left_without_a_journal_is_told(rec, launch, home, monkeypatch, qapp, clip, broken):  # noqa: F811
    source, path = rec._mp4_path, home / "recordings.json"
    if broken == "unwritable":
        path.unlink()
        with monkeypatch.context() as m:
            m.setattr(journal, "write_json", lambda *_a: (_ for _ in ()).throw(OSError("disk full")))
            journal.save(rec._session)
    elif broken == "corrupted":
        path.write_bytes(path.read_bytes()[:30])
    else:
        path.unlink()
    app = launch()
    assert pump(qapp, lambda: app.toasts, 10)
    assert source.name in app.toasts[-1] and str(source.parent) in app.toasts[-1]
    assert source.read_bytes() == clip  # 기록에 없으므로 옮기거나 지우지 않는다


def test_5_source_that_cannot_be_moved_is_told(rec, monkeypatch, clip):  # noqa: F811
    source = rec._mp4_path
    monkeypatch.setattr(os, "rename", lambda *_a: (_ for _ in ()).throw(PermissionError("locked")))
    monkeypatch.setattr(shutil, "copyfile", lambda *_a: (_ for _ in ()).throw(OSError("disk full")))
    assert recording.recover_sessions(journal.load()) == [(source, "left")]
    assert source.read_bytes() == clip


# --- 6. 깨진 GIF · 복구 중 다시 종료 ---

@pytest.mark.parametrize("cut", ["half", "half_closed", "head"])
def test_6_broken_gif_is_not_called_whole(rec, monkeypatch, clip, cut):  # noqa: F811
    monkeypatch.setattr(recording, "_mp4_seconds", lambda _p: 0.0)  # 확신하지 못해 원본도 남긴다
    rec.run()
    monkeypatch.undo()
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    monkeypatch.setattr(recording, "captures_dir", lambda: rec.final)
    data = rec.done[0].read_bytes()
    session = journal.Session()
    gif, video = session.temp(rec.work, "gif"), session.temp(rec.work, "mp4")
    gif.write_bytes({"half": data[:len(data) // 2], "half_closed": data[:len(data) // 2] + b";",
                     "head": data[:20]}[cut])
    video.write_bytes(clip)
    session.files, session.temps = [gif, video], []
    journal.save(session)
    states = {p.suffix: state for p, state in recording.recover_sessions(journal.load())}
    assert states[".mp4"] == "whole" and states.get(".gif") in ("partial", "damaged")


@pytest.mark.parametrize("how", ["killed", "failed_once", "failed_from_then_on"])
@pytest.mark.parametrize("case", ["rename", "other_drive", "repack", "repack_other_drive"])
def test_6_recovery_stopped_at_any_step_makes_no_copy(rec, monkeypatch, tmp_path, clip, case, how):  # noqa: F811
    if not rec.through_work:
        pytest.skip("작업 폴더를 거치지 않음")
    if "repack" in case:
        whole = tmp_path / "whole.mp4"
        whole.write_bytes(clip)
        subprocess.run([str(FFMPEG), "-v", "error", "-y", "-i", str(whole), "-c", "copy", "-movflags",
                        "+frag_keyframe+empty_moov+default_base_moof", str(rec._mp4_path)], check=True)
    data, steps = rec._mp4_path.read_bytes(), 0
    for at in range(1, 40):
        for folder in (rec.final, rec.work):
            for path in folder.iterdir():
                path.unlink()
        session = journal.Session()
        source = session.temp(rec.work, "mp4")
        source.write_bytes(data)
        session.files, session.temps = [source], []
        journal.save(session)
        with monkeypatch.context() as m:
            if "other_drive" in case:
                real = os.rename

                def rename(src, dst):
                    if os.path.dirname(src) != os.path.dirname(dst):
                        raise OSError(errno.EXDEV, "different drive")
                    real(src, dst)

                m.setattr(os, "rename", rename)
            faults = Faults(m, at, how == "failed_from_then_on", Killed() if how == "killed" else None)
            try:
                recording.recover_sessions(journal.load())
            except Killed:
                pass
            hit = faults.hit
        assert videos(rec.final, rec.work), at
        recording.recover_sessions(journal.load())
        left, = videos(rec.final, rec.work)
        assert left.parent == rec.final and recording._video_state(left) == "whole", at
        assert names(rec.work) == [] and names(rec.final) == [left.name] and journal.load() == [], at
        if not hit:
            break
        steps += 1
    assert steps >= 2 and not hit
