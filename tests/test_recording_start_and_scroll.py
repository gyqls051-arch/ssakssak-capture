"""녹화 시작 때 꺼지는 인코더, 뽑힌 드라이브, 긴 녹화 확인, 드문드문한 화면의 스크롤 캡처."""
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from ssakkimchi import recording
from ssakkimchi import recording_journal as journal


class FakeProcess:
    """rc가 None이면 계속 돌고, 숫자면 띄우자마자 꺼진 ffmpeg."""
    pid, stdin = 0, None

    def __init__(self, rc):
        self.returncode = rc

    def poll(self):
        return self.returncode

    def communicate(self, *_args, **_kwargs):
        self.returncode = 0


@pytest.fixture
def controller(monkeypatch, tmp_path):
    folder = tmp_path / "captures"
    folder.mkdir()
    monkeypatch.setattr(journal, "recordings_path", lambda: tmp_path / "recordings.json")
    monkeypatch.setattr(recording, "captures_dir", lambda: folder)
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: "ffmpeg.exe")
    monkeypatch.setattr(recording, "crash_safe_args", lambda _ffmpeg: ())
    monkeypatch.setattr(recording, "_ascii_workspace_if_needed", lambda _folder: None)
    monkeypatch.setattr(recording, "_job_assign_pid", lambda _pid: None)
    item = recording.RecordingController()
    item.folder = folder
    yield item
    item.cancel()


def test_missing_gpu_encoders_do_not_cost_the_first_seconds(controller, monkeypatch, qapp):
    """그래픽 카드가 없는 인코더도 목록에는 있다. 하나에 1초씩 걸리면 앞부분이 녹화되지 않는다."""
    launched = []

    def popen(cmd, **_kwargs):
        encoder = cmd[cmd.index("-c:v") + 1]
        launched.append(encoder)
        return FakeProcess(1 if encoder in ("h264_nvenc", "h264_qsv", "h264_amf") else None)

    monkeypatch.setattr(recording.subprocess, "Popen", popen)
    monkeypatch.setattr(recording, "available_encoders",
                        lambda: ("h264_nvenc", "h264_qsv", "h264_amf", "h264_mf", "mpeg4"))
    began = time.monotonic()
    assert controller.start(recording.RecordRegion(0, 0, 320, 240)) is None
    while launched[-1] != "h264_mf" and time.monotonic() - began < 5:
        QApplication.processEvents()
        time.sleep(.005)
    assert launched[-1] == "h264_mf" and time.monotonic() - began < 2
    controller.cancel()

    launched.clear()
    assert controller.start(recording.RecordRegion(0, 0, 320, 240)) is None
    assert launched == ["h264_mf"]  # 이 PC에서 되는 것부터 쓴다


def test_video_on_an_unplugged_drive_stays_on_record(controller, tmp_path):
    controller._open_session("mp4", controller.folder, controller.folder)
    video = controller._mp4_path
    video.write_bytes(b"x" * 100)
    controller.folder.rename(tmp_path / "unplugged")
    failed = []
    controller.failed.connect(lambda message, kept: failed.append(kept))
    controller._fail("녹화가 비정상 종료됨")
    assert failed == [None]
    session, = journal.load()  # 다시 꽂으면 다음 실행이 찾아 정리한다
    assert session.files == [video]


def test_nothing_is_left_on_record_when_the_file_was_removed(controller):
    controller._open_session("mp4", controller.folder, controller.folder)
    controller._mp4_path.unlink()
    controller._fail("녹화가 비정상 종료됨")
    assert journal.load() == []


def test_a_long_recording_gets_more_time_to_be_checked(monkeypatch):
    """시간이 모자라면 끝까지 읽지 못한 것으로 보고, 앞 1초만 재생되는 조각 파일을 그대로 둔다."""
    limits = []

    class Check(FakeProcess):
        def communicate(self, timeout=None):
            limits.append(timeout)
            return b"out_time_us=1000000\n", None

    monkeypatch.setattr(recording, "find_ffmpeg", lambda: "ffmpeg.exe")
    monkeypatch.setattr(recording, "_job_assign_pid", lambda _pid: None)
    monkeypatch.setattr(recording.subprocess, "Popen", lambda *_a, **_k: Check(0))
    for size in (10, 3_000_000_000):
        monkeypatch.setattr(Path, "stat", lambda _self, size=size, **_k: SimpleNamespace(st_size=size))
        assert recording._readable_seconds(Path("a.mp4")) == 1.0
    assert limits == [recording.CHECK_TIMEOUT_S, 3000]
