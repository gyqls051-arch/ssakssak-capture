"""원칙: 원본은 지우기 바로 전에 최종 파일이 우리가 만든 바로 그 파일임을 내용으로 확인했을 때만 지운다.

조금이라도 불명확하면 원본을 남긴다. 두 벌이 남는 것은 괜찮고, 한 벌도 안 남는 것은 안 된다 (2026-12-16)."""
import errno
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QMessageBox

from ssakkimchi import capture_storage, recording
from ssakkimchi import recording_journal as journal
from test_keep_recordings import FFMPEG, clip, rec  # noqa: F401 (pytest fixture)
from test_restart_state import home, image, launch, pump  # noqa: F401 (pytest fixture)
from test_review_round2 import Faults, Killed, videos

pytestmark = pytest.mark.skipif(not FFMPEG.is_file(), reason="번들 ffmpeg 없음")


def make(path, source, args=("-t", "1")):
    subprocess.run([str(FFMPEG), "-v", "error", "-y", "-f", "lavfi", "-i", source, *args,
                    *(() if path.suffix == ".gif" else ("-c:v", "mpeg4")), str(path)],
                   check=True)
    return path.read_bytes()


@pytest.fixture
def other(tmp_path):
    """길이와 화면 크기가 같은 다른 영상."""
    folder = tmp_path / "other"
    folder.mkdir()
    return make(folder / "other.mp4", "testsrc=s=320x240:r=30")


@pytest.fixture
def other_drive(monkeypatch):
    real = os.rename

    def rename(src, dst):
        if os.path.dirname(src) != os.path.dirname(dst):
            raise OSError(errno.EXDEV, "different drive")
        real(src, dst)

    monkeypatch.setattr(os, "rename", rename)


def same_or_kept(folders, data):
    return [p for p in videos(*folders) if p.read_bytes() == data]


# --- 1. 다른 드라이브로 복사한 직후 꺼지고, 목적지가 바뀜 ---

@pytest.mark.parametrize("fragmented", [False, True], ids=["copy", "repack"])
def test_1_changed_destination_never_costs_the_source(rec, monkeypatch, other_drive, other, fragmented):  # noqa: F811
    if not rec.through_work:
        pytest.skip("작업 폴더를 거치지 않음")
    source = rec._mp4_path
    if fragmented:
        make(source, "testsrc2=s=320x240:r=30",
             ("-t", "1", "-movflags", "+frag_keyframe+empty_moov+default_base_moof"))
    data, real = source.read_bytes(), os.unlink

    def unlink(path, *a, **k):
        if os.fspath(path) == str(source):
            raise Killed  # 원본을 지우기 바로 전에 꺼짐
        return real(path, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(os, "unlink", unlink)
        with pytest.raises(Killed):
            recording.recover_sessions(journal.load())
    placed, = videos(rec.final)
    placed.write_bytes(other)
    recording.recover_sessions(journal.load())
    assert placed.read_bytes() == other  # 우리 것이 아닌 파일은 지우지도 바꾸지도 않는다
    mine = [p for p in videos(rec.final, rec.work) if p != placed]
    assert mine and (fragmented or mine[0].read_bytes() == data)
    assert all(recording._video_state(p) != "damaged" for p in mine)


def test_1_copy_changed_before_the_source_is_deleted(rec, monkeypatch, other_drive, clip, other):  # noqa: F811
    """꺼지지 않아도, 이름을 바꾼 바로 뒤에 내용이 달라졌으면 원본을 남긴다."""
    if not rec.through_work:
        pytest.skip("작업 폴더를 거치지 않음")
    real = os.rename

    def rename(src, dst):
        real(src, dst)
        with open(dst, "wb") as f:
            f.write(other)

    monkeypatch.setattr(os, "rename", rename)
    found = recording.recover_sessions(journal.load())
    assert same_or_kept((rec.final, rec.work), clip)
    assert found == [(rec._mp4_path, "left")]


# --- 2. 종료 창이 열린 동안 ---

@pytest.fixture
def prompt(rec, launch, monkeypatch, qapp):  # noqa: F811
    journal.drop(rec._session)
    app = launch()
    app._recorder.cancel()
    app._recorder = rec
    journal.save(rec._session)
    rec.finished.connect(app._on_recording_finished)
    rec.failed.connect(app._on_recording_failed)

    def quit_with(button, meanwhile):
        def answer(_box):
            worker = rec._gif_worker
            pump(qapp, worker.isFinished, 20)
            pump(qapp, seconds=.3)
            gif, = rec.final.glob("*_record*.gif")
            try:
                meanwhile(gif)
            except PermissionError:
                pass  # 확인한 GIF를 붙잡고 있어 아무도 바꾸지 못한다

        monkeypatch.setattr(QMessageBox, "exec", answer)
        monkeypatch.setattr(QMessageBox, "clickedButton",
                            lambda self: next(b for b in self.buttons() if button in b.text()))
        rec._after_ffmpeg_stop()
        app.quit()
        pump(qapp, lambda: app._quitting or not rec.is_active(), 10)
        pump(qapp, seconds=.2)

    return quit_with


def cut(gif):
    with gif.open("r+b") as f:
        f.truncate(gif.stat().st_size // 2)


def replace(gif):
    gif.unlink()
    gif.write_bytes(b"someone else's file")


@pytest.mark.parametrize("button", ["저장하고 종료", "종료하지 않기", "원본 영상만 남기고 종료"])
@pytest.mark.parametrize("change", [cut, replace, lambda gif: gif.unlink()], ids=["cut", "replaced", "deleted"])
def test_2_gif_changed_while_asking(rec, prompt, clip, button, change):  # noqa: F811
    changed = []

    def meanwhile(gif):
        change(gif)
        changed.append((gif, gif.read_bytes() if gif.exists() else None))

    prompt(button, meanwhile)
    for gif, data in changed:  # 바뀌었다면 그 파일은 우리 것이 아니다
        assert same_or_kept((rec.final, rec.work), clip)
        assert (gif.read_bytes() if gif.exists() else None) == data
    if "원본" in button:
        assert same_or_kept((rec.final, rec.work), clip)
    recording.recover_sessions(journal.load())
    good = [p for p in videos(rec.final) if p.read_bytes() == clip or
            (p.suffix == ".gif" and recording._gif_state(p) == "whole")]
    assert good


def test_2_gif_changed_right_after_it_was_saved(rec, monkeypatch, clip):  # noqa: F811
    """길이가 같고 끝까지 열려도 우리가 만든 내용이 아니면 원본을 남긴다."""
    make_gif = [str(FFMPEG), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=720x540:r=12", "-t", "1"]
    real = os.rename

    def rename(src, dst):
        real(src, dst)
        if str(dst).endswith(".gif"):
            subprocess.run([*make_gif, str(dst)], check=True)

    monkeypatch.setattr(os, "rename", rename)
    rec.run()
    assert same_or_kept((rec.final,), clip)


# --- 3. 이름이 겹치지 않음 ---

def old_names(stamp, kind, ext):
    return {f"{stamp}_{kind}.{ext}"} | {f"{stamp}_{kind}_{n}.{ext}" for n in range(1, 100)}


def test_3_final_names_are_never_the_ones_1_0_7_uses(rec, clip):  # noqa: F811
    stamp = f"{rec._session.started:%Y-%m-%d_%H-%M-%S}"
    rec.run()
    assert rec.done[0].name not in old_names(stamp, "record", "gif")
    assert rec.done[0].name.startswith(f"{stamp}_record_")


def test_3_pictures_taken_in_the_same_second(monkeypatch, tmp_path):
    monkeypatch.setattr(capture_storage, "captures_dir", lambda: tmp_path)
    paths = [capture_storage.save_image(image(), "region") for _ in range(20)]
    assert len(set(paths)) == 20 and all(p.stat().st_size for p in paths)
    for path in paths:
        assert "_region_" in path.name and path.name not in old_names(path.name[:19], "region", "png")


def test_3_picture_never_replaces_a_file(monkeypatch, tmp_path):
    """임시 파일에 쓰는 사이 다른 앱이 같은 최종 이름을 먼저 만들어도 덮어쓰지 않는다."""
    monkeypatch.setattr(capture_storage, "captures_dir", lambda: tmp_path)
    stamp = "2026-12-20_12-00-00"
    monkeypatch.setattr(capture_storage, "datetime",
                        SimpleNamespace(now=lambda: SimpleNamespace(strftime=lambda _fmt: stamp)))
    tails = (f"{n:06x}" + "0" * 26 for n in range(1, 10))
    monkeypatch.setattr(capture_storage, "uuid",
                        SimpleNamespace(uuid4=lambda: SimpleNamespace(hex=next(tails))))
    mine = tmp_path / f"{stamp}_region_000001.png"

    class OtherAppWins:
        def isNull(self):
            return False

        def save(self, path, _fmt):
            Path(path).write_bytes(b"png")
            mine.write_bytes(b"mine")
            return True

    path = capture_storage.save_image(OtherAppWins(), "region")
    assert mine.read_bytes() == b"mine"
    assert path is not None and path != mine and path.read_bytes() == b"png"


# --- 4. 깨진 기록 ---

@pytest.mark.parametrize("gif", [None, "half", "whole"])
def test_4_source_listed_as_a_temp_is_not_deleted(rec, home, clip, gif):  # noqa: F811
    source = rec._mp4_path
    temps = [str(source)]
    if gif:
        path = rec._session.path(source.parent, "gif")
        make(path, "testsrc2=s=64x64:r=12", ("-t", "1")) if gif == "whole" else path.write_bytes(b"GIF8")
        temps.append(str(path))
    (home / "recordings.json").write_text(json.dumps(
        {"sessions": [{"id": rec._session.id, "files": [], "temps": temps}]}), encoding="utf-8")
    found = recording.recover_sessions(journal.load())
    assert same_or_kept((rec.final, rec.work), clip)
    assert any(path.read_bytes() == clip for path, _state in found)  # 위치를 알린다


@pytest.mark.parametrize("name", ["mp4", "mov", "gif.mp4", "txt", "part.mp4"])
def test_4_only_known_kinds_are_deleted(rec, home, name):  # noqa: F811
    path = rec._session.path(rec.work, name)
    path.write_bytes(b"something")
    (home / "recordings.json").write_text(json.dumps(
        {"sessions": [{"id": rec._session.id, "files": [], "temps": [str(path)]}]}), encoding="utf-8")
    recording.recover_sessions(journal.load())
    assert [p for p in (*rec.final.iterdir(), *rec.work.iterdir()) if p.read_bytes() == b"something"]


def test_4_gif_is_kept_when_the_source_was_only_said_to_be_moved(rec, home, other):  # noqa: F811
    """원본은 없고, 옮겼다는 자리에는 남의 파일이 있다. 남은 GIF가 유일한 결과일 수 있다."""
    session, mine = rec._session, rec.final / "x.mp4"
    rec._mp4_path.unlink()
    mine.write_bytes(other)
    gif = session.temp(rec.work, "gif")
    make(gif, "testsrc2=s=64x64:r=12", ("-t", "1"))
    data = gif.read_bytes()
    gif.write_bytes(data[:-200])  # 끝이 조금 잘림
    raw = json.loads((home / "recordings.json").read_text(encoding="utf-8"))
    raw["sessions"][0]["moved"] = {str(rec._mp4_path): [str(mine), str(rec._mp4_path), ""]}
    (home / "recordings.json").write_text(json.dumps(raw), encoding="utf-8")
    recording.recover_sessions(journal.load())
    assert [p for p in videos(rec.final, rec.work) if p.read_bytes() == data[:-200]]
    assert mine.read_bytes() == other


# --- 5. 한글 폴더용 작업 폴더를 만들 수 없음 ---

def test_5_missing_work_folder_is_told_and_the_app_goes_on(launch, monkeypatch, tmp_path, qapp):  # noqa: F811
    captures = tmp_path / "캡처"
    captures.mkdir()
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: str(FFMPEG))
    monkeypatch.setattr(recording, "available_encoders", lambda: ("mpeg4",))
    monkeypatch.setattr(recording, "captures_dir", lambda: captures)
    monkeypatch.setattr(recording.tempfile, "gettempdir", lambda: str(tmp_path))
    blocker = recording._workspace()
    blocker.write_bytes(b"")  # 같은 이름의 파일이 있어 폴더를 만들 수 없다
    app = launch()
    for mode in ("mp4", "gif"):
        app._start_recording_with_rect(QRect(0, 0, 64, 64), qapp.primaryScreen(), mode)
        assert "임시 폴더" in app.toasts[-1] and str(blocker) in app.toasts[-1]
        assert not app._recorder.is_active() and app._record_mode is None
    app._on_region_captured(image())  # 다른 기능은 계속 쓸 수 있다
    blocker.unlink()
    recording._workspace().mkdir()
    started = []
    monkeypatch.setattr(app._recorder, "_launch", lambda *_a: started.append(1) or "stop here")
    app._start_recording_with_rect(QRect(0, 0, 64, 64), qapp.primaryScreen(), "mp4")
    assert started  # 폴더가 생기면 다시 녹화할 수 있다


# --- 화면이 멈추지 않음 ---

@pytest.mark.parametrize("mode", ["mp4", "failed"])
def test_slow_copy_does_not_freeze_the_window(rec, monkeypatch, other_drive, qapp, clip, mode):  # noqa: F811
    """다른 드라이브로 옮기는 긴 복사는 화면 스레드 밖에서 한다."""
    if not rec.through_work:
        pytest.skip("작업 폴더를 거치지 않음")
    real = shutil.copyfile
    monkeypatch.setattr(shutil, "copyfile", lambda a, b: (time.sleep(1.5), real(a, b))[1])
    rec._mode = "mp4"
    begin = time.monotonic()
    rec._after_ffmpeg_stop() if mode == "mp4" else rec._on_async_stop_complete(False)
    assert time.monotonic() - begin < .5 and rec.is_active() and rec.is_saving()
    assert pump(qapp, lambda: rec.done or rec.errors, 20)
    path = rec.done[0] if mode == "mp4" else rec.errors[0][1]
    assert path.read_bytes() == clip and path.parent == rec.final and not rec.is_active()
    assert videos(rec.work) == []
