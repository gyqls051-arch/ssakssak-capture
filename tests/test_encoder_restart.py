"""녹화 도중 인코더가 꺼져 다시 시작해도, 그때까지 녹화한 영상을 덮어쓰지 않는다 (2026-12-16)."""
import msvcrt
import subprocess
import time
from pathlib import Path

import pytest

from ssakkimchi import recording
from ssakkimchi import recording_journal as journal
from test_restart_state import home, launch, pump  # noqa: F401 (pytest fixture)
from test_review_blockers import FFMPEG, decoded_seconds, needs_ffmpeg, recorder  # noqa: F401 (pytest fixture)


def die_first(monkeypatch, *limits):
    """n번째로 띄운 녹화는 limits[n]초 뒤에 스스로 꺼진다. 0이면 아무것도 쓰지 못하고 꺼진다."""
    real, left = recording.subprocess.Popen, list(limits)

    def popen(cmd, **kwargs):
        if "gdigrab" in cmd and left:
            seconds = left.pop(0)
            if seconds == 0:
                return real([str(FFMPEG), "-v", "quiet", "-i", "nothing"], **kwargs)
            cmd = [*cmd[:-2], "-t", str(seconds), *cmd[-2:]]
        return real(cmd, **kwargs)

    monkeypatch.setattr(recording.subprocess, "Popen", popen)
    monkeypatch.setattr(recording, "available_encoders", lambda: ("libopenh264", "mpeg4", "mpeg4"))


def steady(item):
    """PC가 바빠 ffmpeg가 늦게 떠도, 일찍 꺼진 것으로 보는 시간(2초)을 넘기지 않게 한다."""
    item.progress.connect(lambda _s: setattr(item, "_elapsed", min(item._elapsed, 1)))


def run(item, qapp, mode, seconds):
    steady(item)
    assert item.start(recording.RecordRegion(0, 0, 320, 240), mode=mode) is None
    pump(qapp, lambda: item.events, seconds)
    item.stop()
    assert pump(qapp, lambda: item.events, 30)
    return item.events[0]


@needs_ffmpeg
@pytest.mark.parametrize("mode", ["mp4", "gif"])
def test_video_before_the_restart_is_kept(recorder, monkeypatch, qapp, mode):  # noqa: F811
    die_first(monkeypatch, 1.5)
    kind, path = run(recorder, qapp, mode, 4)
    assert kind == "finished" and path.suffix == f".{mode}"
    files = sorted(recorder.captures.iterdir())
    assert len(files) == 2 and path in files
    earlier, = [p for p in files if p != path]
    assert recorder.earlier_videos == [earlier] and earlier.suffix == ".mp4"
    assert 1.3 <= decoded_seconds(earlier) <= 1.7 and decoded_seconds(path) > 1
    assert "ssakrec" not in earlier.name and journal.load() == [] and not recorder.is_active()


@needs_ffmpeg
def test_video_is_kept_when_every_restart_fails(recorder, monkeypatch, qapp):  # noqa: F811
    die_first(monkeypatch, 1.5, 0, 0)
    kind, _kept = run(recorder, qapp, "mp4", 8)
    assert kind == "failed"
    earlier, = recorder.captures.iterdir()
    assert recorder.earlier_videos == [earlier] and decoded_seconds(earlier) > 1.3


@needs_ffmpeg
def test_empty_output_is_not_kept_or_told(recorder, monkeypatch, qapp):  # noqa: F811
    die_first(monkeypatch, 0)
    kind, path = run(recorder, qapp, "mp4", 4)
    assert kind == "finished" and recorder.earlier_videos == []
    assert list(recorder.captures.iterdir()) == [path]


@needs_ffmpeg
def test_video_before_the_restart_survives_quitting(recorder, monkeypatch, qapp):  # noqa: F811
    die_first(monkeypatch, 1.5)
    steady(recorder)
    assert recorder.start(recording.RecordRegion(0, 0, 320, 240), mode="mp4") is None
    pump(qapp, seconds=4)
    recorder.cancel()
    found = recording.recover_sessions(journal.load())
    assert len(found) == 2 and all(decoded_seconds(path) > 1 for path, _state in found)


@needs_ffmpeg
def test_no_room_for_a_new_file_keeps_the_first_video(recorder, monkeypatch, qapp):  # noqa: F811
    die_first(monkeypatch, 1.5)
    steady(recorder)
    assert recorder.start(recording.RecordRegion(0, 0, 320, 240), mode="mp4") is None
    real = Path.open

    def full(self, mode="r", *args, **kwargs):
        if mode == "xb" and self.name.startswith("ssakrec_"):
            raise OSError("disk full")
        return real(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", full)
    assert pump(qapp, lambda: recorder.events, 15)
    kind, kept = recorder.events[0]
    assert kind == "failed" and decoded_seconds(kept) > 1.3


@pytest.mark.parametrize("failed", [False, True])
def test_both_videos_are_told(launch, tmp_path, failed):  # noqa: F811
    app = launch()
    app._recorder.earlier_videos = [tmp_path / "a.mp4"]
    if failed:
        app._on_recording_failed("녹화 실패", None)
    else:
        app._on_recording_finished(tmp_path / "b.mp4", "mp4")
        assert "b.mp4" in app.toasts[-1] and "영상이 2개" in app.toasts[-1]
    assert str(tmp_path / "a.mp4") in app.toasts[-1]


def test_file_is_released_when_it_cannot_be_opened(monkeypatch, tmp_path):
    path = tmp_path / "a.gif"
    path.write_bytes(b"x")
    with monkeypatch.context() as m:
        m.setattr(msvcrt, "open_osfhandle", lambda *_a: (_ for _ in ()).throw(OSError("too many files")))
        assert recording._open_if_ours(path, recording._digest(path)) is None
    path.unlink()  # 핸들이 남아 있으면 지울 수 없다
    assert not path.exists()
