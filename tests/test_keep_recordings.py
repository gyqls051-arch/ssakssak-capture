"""녹화 원본은 결과가 확인되기 전까지 어떤 실패에서도 사라지지 않는다."""
import errno
import getpass
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog

from conftest import ROOT
from ssakkimchi import recording, safe_json
from ssakkimchi import recording_journal as journal
from test_restart_state import home, launch  # noqa: F401 (pytest fixture)

FFMPEG = ROOT / "bin" / "ffmpeg.exe"
pytestmark = pytest.mark.skipif(not FFMPEG.is_file(), reason="번들 ffmpeg 없음")
REAL_POPEN = subprocess.Popen


def disk_full(*_a, **_k):
    raise OSError(errno.ENOSPC, "No space left on device")


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("clip") / "clip.mp4"
    subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30",
                    "-t", "1", "-c:v", "mpeg4", str(path)], check=True)
    return path.read_bytes()


@pytest.fixture(params=["captures", "캡처"], ids=["direct", "workspace"])
def rec(request, monkeypatch, tmp_path, qapp, clip, home):  # noqa: F811
    """GIF용 녹화를 막 정지한 상태. 저장 폴더가 영문이면 바로, 한글이면 작업 폴더를 거친다."""
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    final, work = tmp_path / request.param, recording._workspace()
    final.mkdir()
    work.mkdir()
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    monkeypatch.setattr(recording, "captures_dir", lambda: final)
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    item = recording.RecordingController()
    item.through_work = request.param == "캡처"
    item._open_session("gif", work if item.through_work else final, final)
    item._mp4_path.write_bytes(clip)
    item.done, item.errors, item.final, item.work = [], [], final, work
    item.finished.connect(lambda path, _kind: item.done.append(path))
    item.failed.connect(lambda message, kept: item.errors.append((message, kept)))

    def run():
        item._after_ffmpeg_stop()
        end = time.monotonic() + 30
        while not (item.done or item.errors) and time.monotonic() < end:
            qapp.processEvents()
            time.sleep(.005)

    item.run = run
    yield item
    item.cancel()


def names(folder):
    return sorted(p.name for p in folder.iterdir())


def wait_for(item, seconds=15):
    """저장 폴더로 옮기는 일은 뒤에서 한다."""
    end = time.monotonic() + seconds
    while not (item.done or item.errors) and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(.005)


def assert_kept(item, clip):
    wait_for(item)
    (message, kept), = item.errors
    assert item.done == [] and message
    assert kept.read_bytes() == clip and recording._recording_is_readable(kept)
    assert kept.parent == item.final and kept.suffix == ".mp4" and "ssakrec" not in kept.name
    assert names(item.final) == [kept.name] and names(item.work) == []
    assert not item.is_active()


def test_source_goes_only_after_the_gif_is_in_place(rec):
    rec.run()
    path, = rec.done
    assert rec.errors == [] and recording._recording_is_readable(path)
    assert names(rec.final) == [path.name] and names(rec.work) == []


def break_ffmpeg(monkeypatch, step):
    """palettegen · paletteuse 단계에서 진짜 ffmpeg가 없는 폴더에 쓰게 해 실패시킨다."""
    def popen(cmd, **kwargs):
        if any(step in part for part in cmd):
            cmd = [*cmd[:-1], str(Path(cmd[-1]).parent / "missing" / "x.gif")]
        return REAL_POPEN(cmd, **kwargs)
    monkeypatch.setattr(recording.subprocess, "Popen", popen)


@pytest.mark.parametrize("step", ["palettegen", "paletteuse"])
def test_failed_conversion_keeps_the_source(rec, monkeypatch, clip, step):
    break_ffmpeg(monkeypatch, step)
    rec.run()
    assert_kept(rec, clip)


@pytest.mark.parametrize("cut", [0, 1, 2000])
def test_gif_cut_short_by_a_full_disk_is_not_trusted(rec, monkeypatch, clip, cut):
    """ffmpeg가 성공했다고 해도 파일이 잘렸으면 원본을 남긴다."""
    real = recording._GifConvertWorker._opens_to_the_end

    def truncated(self, gif, seconds):
        data = gif.read_bytes()
        gif.write_bytes(data[:-cut] if cut else b"")
        return real(self, gif, seconds)

    monkeypatch.setattr(recording._GifConvertWorker, "_opens_to_the_end", truncated)
    rec.run()
    assert_kept(rec, clip)


def test_gif_missing_its_second_half_is_not_trusted(rec, monkeypatch, clip):
    """끝 표시가 있고 오류 없이 풀려도, 만든 길이보다 짧으면 믿지 않는다."""
    real = recording._GifConvertWorker._opens_to_the_end

    def half(self, gif, seconds):
        data = gif.read_bytes()
        gif.write_bytes(data[:len(data) // 2] + b";")
        return real(self, gif, seconds)

    monkeypatch.setattr(recording._GifConvertWorker, "_opens_to_the_end", half)
    rec.run()
    assert_kept(rec, clip)


def test_conversion_that_never_ends_is_given_up(rec, monkeypatch, clip):
    def popen(cmd, **kwargs):
        if any("paletteuse" in part for part in cmd):
            cmd = [sys.executable, "-c", "import time; time.sleep(60)"]
        return REAL_POPEN(cmd, **kwargs)

    monkeypatch.setattr(recording.subprocess, "Popen", popen)
    monkeypatch.setattr(recording, "_mp4_seconds", lambda _p: -5.8)  # 제한 시간 2초
    begin = time.monotonic()
    rec.run()
    assert time.monotonic() - begin < 15
    assert_kept(rec, clip)


def test_unsure_source_is_kept_beside_the_gif(rec, monkeypatch, clip):
    """변환은 됐지만 원본의 길이를 확인할 수 없으면 둘 다 남기고 알린다."""
    kept = []
    rec.finished.connect(lambda _path, _kind, source: kept.append(source))
    monkeypatch.setattr(recording, "_mp4_seconds", lambda _p: 0.0)
    rec.run()
    assert rec.errors == [] and kept[0].read_bytes() == clip
    assert names(rec.final) == sorted([rec.done[0].name, kept[0].name]) and names(rec.work) == []
    assert "ssakrec" not in kept[0].name


@pytest.mark.parametrize("fail", [False, True])
def test_worker_is_kept_until_its_thread_ends(rec, monkeypatch, fail):
    """끝나지 않은 QThread를 놓으면 앱이 통째로 죽는다(2026-12-16 시험 중 발견)."""
    if fail:
        break_ffmpeg(monkeypatch, "palettegen")
    real = recording._GifConvertWorker.run

    def slow(self):
        real(self)
        time.sleep(.3)

    monkeypatch.setattr(recording._GifConvertWorker, "run", slow)
    rec._after_ffmpeg_stop()
    worker, running = rec._gif_worker, []
    rec.finished.connect(lambda *_: running.append(worker.isRunning()))
    rec.failed.connect(lambda *_: running.append(worker.isRunning()))
    end = time.monotonic() + 20
    while not running and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(.005)
    worker.wait(5000)
    assert running == [False]


def test_ffmpeg_that_cannot_start_keeps_the_source(rec, monkeypatch, clip):
    monkeypatch.setattr(recording.subprocess, "Popen", disk_full)
    rec._after_ffmpeg_stop()
    rec._gif_worker.wait(5000)
    end = time.monotonic() + 5
    while not rec.errors and time.monotonic() < end:
        QApplication.processEvents()
    (_message, kept), = rec.errors
    assert kept.read_bytes() == clip


def test_missing_ffmpeg_keeps_the_source(rec, monkeypatch, clip):
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: None)
    rec.run()
    (_message, kept), = rec.errors
    assert kept.read_bytes() == clip and kept.parent == rec.final


def test_app_closing_during_conversion_keeps_the_source(rec, clip):
    source = rec._mp4_path
    rec._after_ffmpeg_stop()
    time.sleep(.05)
    rec.cancel()
    assert rec.done == [] and source.read_bytes() == clip
    # 다음 실행: 저장 폴더로 옮긴다
    (path, state), = recording.recover_sessions(journal.load())
    assert path.read_bytes() == clip and state == "whole"
    assert names(rec.final) == [path.name] and names(rec.work) == []
    assert journal.load() == []


def test_process_killed_during_conversion_keeps_the_source(tmp_path, monkeypatch, home):  # noqa: F811
    """작업 관리자로 끝낸 것과 같은 강제 종료."""
    captures = tmp_path / "captures"
    captures.mkdir()
    source = tmp_path / "long.mp4"
    subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30",
                    "-t", "20", "-c:v", "mpeg4", str(source)], check=True)
    before = source.read_bytes()
    code = (
        "import sys; from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from ssakkimchi import recording\n"
        "app = QCoreApplication([]); item = recording.RecordingController()\n"
        "recording.find_ffmpeg = lambda: sys.argv[2]\n"
        "folder = Path(sys.argv[3]); item._open_session('gif', folder, folder)\n"
        "item._mp4_path.write_bytes(Path(sys.argv[4]).read_bytes())\n"
        "item._after_ffmpeg_stop(); app.exec()\n")
    child = REAL_POPEN([sys.executable, "-B", "-c", code, str(ROOT), str(FFMPEG), str(captures), str(source)])
    end = time.monotonic() + 30
    while not any(p.stat().st_size for p in captures.glob("ssakrec_*.gif")) and time.monotonic() < end:
        assert child.poll() is None
        time.sleep(.01)
    child.kill()
    child.wait()
    time.sleep(.5)  # Job Object가 ffmpeg를 끝낼 시간
    left, = captures.glob("*.mp4")
    assert left.read_bytes() == before
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    monkeypatch.setattr(recording, "captures_dir", lambda: captures)
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    (kept, state), = recording.recover_sessions(journal.load())
    assert state == "whole"
    assert kept.read_bytes() == before and names(captures) == [kept.name]


# --- 저장 폴더에 쓸 수 없음 · 디스크 꽉 참 ---

def no_rename_across_drives(monkeypatch):
    """다른 드라이브처럼 이름 바꾸기는 안 되고 복사만 되는 상태."""
    real = os.rename

    def rename(src, dst):
        if Path(src).parent != Path(dst).parent:
            raise OSError(errno.EXDEV, "different drive")
        real(src, dst)

    monkeypatch.setattr(recording.os, "rename", rename)


def test_full_disk_while_moving_keeps_the_only_copy(monkeypatch, tmp_path, clip, home):  # noqa: F811
    src, folder = tmp_path / "a.mp4", tmp_path / "out"
    src.write_bytes(clip)
    folder.mkdir()
    session = journal.Session()
    no_rename_across_drives(monkeypatch)

    def half(a, b):
        Path(b).write_bytes(Path(a).read_bytes()[:100])
        disk_full()

    monkeypatch.setattr(recording.shutil, "copyfile", half)
    with pytest.raises(OSError):
        recording._place(src, "record", folder, session)
    assert src.read_bytes() == clip and names(folder) == []
    monkeypatch.setattr(recording.shutil, "copyfile", lambda a, b: Path(b).write_bytes(b"short"))
    with pytest.raises(OSError):
        recording._place(src, "record", folder, session)
    assert src.read_bytes() == clip and names(folder) == []
    monkeypatch.undo()
    no_rename_across_drives(monkeypatch)
    dst = recording._place(src, "record", folder, session)
    assert dst.read_bytes() == clip and not src.exists() and names(folder) == [dst.name]


@pytest.mark.parametrize("fail_gif", [False, True])
def test_captures_folder_lost_after_recording(rec, monkeypatch, clip, fail_gif):
    """USB 분리 등으로 마지막에 옮기지 못하면, 있던 자리에 남기고 그 위치를 알린다."""
    if not rec.through_work:
        pytest.skip("작업 폴더를 거치지 않음")
    if fail_gif:
        break_ffmpeg(monkeypatch, "paletteuse")
    rec.final.rmdir()
    rec.run()
    path = rec.errors[0][1] if fail_gif else rec.done[0]
    assert path.parent == rec.work and recording._recording_is_readable(path)
    if fail_gif:
        assert path.read_bytes() == clip
    # 폴더가 돌아오면 다음 실행 때 옮긴다
    rec.final.mkdir()
    moved = [p for p, _state in recording.recover_sessions(journal.load())]
    assert sorted(p.suffix for p in moved) == ([".mp4"] if fail_gif else [".gif", ".mp4"])
    assert names(rec.work) == []


@pytest.fixture
def denied(tmp_path):
    """실제 Windows 권한으로 쓰기를 막은 폴더."""
    folder = tmp_path / "denied"
    folder.mkdir()
    user = getpass.getuser()
    subprocess.run(["icacls", str(folder), "/deny", f"{user}:(OI)(CI)(WD,AD)"],
                   check=True, capture_output=True)
    yield folder
    subprocess.run(["icacls", str(folder), "/remove:d", user], check=True, capture_output=True)


def test_unwritable_folder_is_told_before_recording(monkeypatch, denied, qapp):
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    monkeypatch.setattr(recording, "available_encoders", lambda: ("mpeg4",))
    monkeypatch.setattr(recording, "captures_dir", lambda: denied)
    item = recording.RecordingController()
    with monkeypatch.context() as m:  # 폴더 권한을 되돌리는 명령까지 막지 않게 여기서만
        m.setattr(recording.subprocess, "Popen", lambda *a, **k: pytest.fail("recording started"))
        message = item.start(recording.RecordRegion(0, 0, 64, 64), mode="gif")
    assert "쓸 수 없습니다" in message and str(denied) in message
    assert not item.is_active()


def test_gif_blocked_by_folder_permission_keeps_the_source(monkeypatch, tmp_path, denied, clip, qapp, home):  # noqa: F811
    """녹화한 뒤 폴더 권한이 막힌 경우: 진짜 ffmpeg가 쓰기에 실패한다."""
    subprocess.run(["icacls", str(denied), "/remove:d", getpass.getuser()], check=True, capture_output=True)
    item, errors = recording.RecordingController(), []
    item._open_session("gif", denied, denied)
    item._mp4_path.write_bytes(clip)
    subprocess.run(["icacls", str(denied), "/deny", f"{getpass.getuser()}:(OI)(CI)(WD,AD)"],
                   check=True, capture_output=True)
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    item.failed.connect(lambda m, kept: errors.append(kept))
    item._after_ffmpeg_stop()
    end = time.monotonic() + 20
    while not errors and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(.005)
    assert errors[0].read_bytes() == clip


# --- 녹화 자체의 실패와 종료 ---

def test_recording_that_dies_midway_is_kept(rec, clip):
    class Dead:
        returncode = 1

        def poll(self):
            return 1

    rec._proc, rec._elapsed, rec._encoders = Dead(), 60, ["mpeg4"]
    rec._on_tick()
    assert_kept(rec, clip)


def test_unfinished_stop_is_kept(rec, clip):
    rec._on_async_stop_complete(False)
    assert_kept(rec, clip)


def test_empty_file_is_not_reported_as_kept(rec):
    rec._mp4_path.write_bytes(b"")
    rec._on_async_stop_complete(False)
    assert rec.errors[0][1] is None and names(rec.final) == [] and names(rec.work) == []


def test_app_closing_while_recording_leaves_a_playable_video(tmp_path, qapp):
    item, path = recording.RecordingController(), tmp_path / "live.mp4"
    item._proc = REAL_POPEN(
        [str(FFMPEG), "-v", "error", "-re", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30",
         "-c:v", "mpeg4", str(path)], stdin=subprocess.PIPE)
    item._mp4_path = path
    time.sleep(1)
    item.cancel()
    assert not item.is_active()
    result = subprocess.run([str(FFMPEG), "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"])
    assert result.returncode == 0


# --- 다음 실행 ---

def test_start_moves_leftovers_and_tells_where(launch, home, monkeypatch, tmp_path, clip, qapp):  # noqa: F811
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    captures, work = home / "captures", recording._workspace()
    captures.mkdir(parents=True)
    work.mkdir()
    converting, broken = recording.RecordingController(), recording.RecordingController()
    converting._open_session("gif", captures, captures)         # 변환 중 꺼짐
    converting._mp4_path.write_bytes(clip)
    for ext in ("gif", "colors.png"):
        converting._session.temp(captures, ext).write_bytes(b"half")
    broken._open_session("mp4", work, captures)                 # 열리지 않는 영상
    broken._mp4_path.write_bytes(clip[:len(clip) // 2])
    mine = {"mine.mp4": b"1", "mine.gif": b"2", "mine.palette.png": b"3", "c_record.mp4": b"4"}
    for name, data in mine.items():
        (captures / name).write_bytes(data)
    app = launch()
    end = time.monotonic() + 10
    while not app.toasts and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(.01)
    assert str(captures) in app.toasts[-1] and "남겨 두었습니다" in app.toasts[-1]
    for name, data in mine.items():  # 사용자 파일은 건드리지 않는다
        assert (captures / name).read_bytes() == data
    new = {p.name: p.read_bytes() for p in captures.iterdir() if p.name not in mine}
    assert len(new) == 2 and names(work) == []
    assert next(d for n, d in new.items() if "recovered" in n) == clip
    assert next(d for n, d in new.items() if "damaged" in n) == clip[:len(clip) // 2]


def test_leftover_stays_when_it_cannot_be_moved(rec, monkeypatch, clip):
    source = rec._mp4_path
    with monkeypatch.context() as m:
        m.setattr(recording, "_place", disk_full)
        assert recording.recover_sessions(journal.load()) == [(source, "left")]
        m.setattr(recording, "captures_dir", disk_full)
        assert recording.recover_sessions(journal.load()) == [(source, "left")]
    assert source.read_bytes() == clip
    assert len(recording.recover_sessions(journal.load())) == 1  # 다음 실행 때 다시 시도한다


def test_damaged_journal_never_points_at_user_files(rec, clip, home, tmp_path):  # noqa: F811
    mine = tmp_path / "mine.mp4"
    mine.write_bytes(clip)
    path, sid = home / "recordings.json", "0" * 32
    for raw in (b"", b"{", b"[]", b'{"sessions": 3}', b'{"sessions": [1, {"id": 5}]}',
                json.dumps({"sessions": [{"id": sid, "files": 1, "temps": [str(mine), "x", 3]}]}).encode()):
        path.write_bytes(raw)
        assert recording.recover_sessions(journal.load()) == []
        assert mine.read_bytes() == clip


def test_failure_message_shows_the_kept_path(launch, tmp_path):  # noqa: F811
    app = launch()
    app._on_recording_failed("GIF로 바꾸지 못했습니다", tmp_path / "a.mp4")
    assert str(tmp_path / "a.mp4") in app.toasts[-1]


def test_palette_export_to_a_blocked_folder_fails_at_once(launch, monkeypatch, denied):  # noqa: F811
    app = launch()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(denied / "colors.txt"), ""))
    app._on_export()
    assert app.toasts[-1] == "내보내기 실패"


def test_failed_palette_export_keeps_the_old_file(launch, monkeypatch, tmp_path):  # noqa: F811
    app, target = launch(), tmp_path / "colors.txt"
    target.write_text("내가 쓰던 파일", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    app._data["palette"] = ["#112233"]
    with monkeypatch.context() as m:
        m.setattr(safe_json.os, "fsync", disk_full)
        app._on_export()
    assert target.read_text(encoding="utf-8") == "내가 쓰던 파일"
    assert app.toasts[-1] == "내보내기 실패" and not list(tmp_path.glob(".colors*"))
    app._on_export()
    assert target.read_text(encoding="utf-8") == "#112233\n"
