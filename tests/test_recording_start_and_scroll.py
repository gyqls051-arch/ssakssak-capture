"""녹화 시작 때 꺼지는 인코더, 뽑힌 드라이브, 긴 녹화 확인, 드문드문한 화면의 스크롤 캡처."""
import random
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from ssakkimchi import recording, scroll_capture
from ssakkimchi import recording_journal as journal
from ssakkimchi.stitch import stitch_frames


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


@pytest.mark.parametrize("known", [(), ("h264_nvenc",)])  # 미리 시험해 안 되는 것을 안 인코더
def test_a_start_that_no_encoder_survives_does_not_blame_the_encoders(controller, monkeypatch, known):
    """화면이 잠기거나 모니터가 빠져 모두 꺼졌는데 그래픽 카드 인코더를 뒤로 미루면, 다음 녹화부터 mpeg4로 찍힌다."""
    order = ("h264_nvenc", "h264_qsv", "h264_mf", "mpeg4")
    launched, broken = [], [True]

    def popen(cmd, **_kwargs):
        launched.append(cmd[cmd.index("-c:v") + 1])
        return FakeProcess(1 if broken[0] else None)

    monkeypatch.setattr(recording.subprocess, "Popen", popen)
    monkeypatch.setattr(recording, "available_encoders", lambda: order)
    controller._failed_encoders.update(known)
    failed = []
    controller.failed.connect(lambda message, _kept: failed.append(message))
    assert controller.start(recording.RecordRegion(0, 0, 320, 240)) is None
    for _ in range(len(order)):
        controller._on_tick()
    assert sorted(launched) == sorted(order) and len(failed) == 1
    assert controller._failed_encoders == set(known)

    broken[0] = False
    launched.clear()
    assert controller.start(recording.RecordRegion(0, 0, 320, 240)) is None
    assert launched == ["h264_qsv" if known else "h264_nvenc"]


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


def sparse_page(pitch):
    """넓고 거의 비어 있는 화면. 스크롤해도 바뀌는 픽셀의 평균은 아주 작다."""
    page = Image.new("RGB", (1800, 3000), "white")
    draw = ImageDraw.Draw(page)
    rng = random.Random(1)
    for y in range(30, 2960, pitch):
        for x in range(40, 200, 8):
            draw.rectangle((x, y + rng.randrange(6), x + 2, y + 8 + rng.randrange(8)), fill="black")
    return page


def scroll_frames(monkeypatch, shots):
    monkeypatch.setattr(scroll_capture.Toast, "show_text", lambda *_a, **_k: None)
    item = scroll_capture.ScrollCaptureController(QRect(0, 0, 40, 40))
    stops = []
    monkeypatch.setattr(item, "stop", lambda: stops.append(1))
    left = list(shots)
    monkeypatch.setattr(item, "_grab_frame", lambda: left.pop(0) if len(left) > 1 else left[0])
    item._frames.append(item._grab_frame())
    for _ in range(400):
        item._tick()
        if stops:
            break
    return item._frames


@pytest.mark.parametrize("pitch", [100, 200])
def test_a_mostly_empty_page_is_scrolled_to_the_end(monkeypatch, pitch):
    page = sparse_page(pitch)
    frames = scroll_frames(monkeypatch, [page.crop((0, y, 1800, y + 1000)) for y in range(0, 2001, 100 + pitch // 7)]
                           + [page.crop((0, 2000, 1800, 3000))])
    result = stitch_frames(frames)
    assert result is not None and result.image.height >= page.height


def test_caret_clock_and_scrollbar_are_not_a_scroll(monkeypatch):
    page = sparse_page(100).crop((0, 0, 1800, 1000))
    other = page.copy()
    draw = ImageDraw.Draw(other)
    draw.rectangle((300, 480, 301, 500), fill="black")      # 깜빡이는 커서
    draw.rectangle((1600, 4, 1680, 20), fill="black")       # 시계
    draw.rectangle((1790, 100, 1796, 900), fill=(150, 150, 150))  # 나타났다 사라지는 스크롤 막대
    assert len(scroll_frames(monkeypatch, [page, other] * 300)) == 1


@pytest.mark.parametrize("at", [(1200, 420), (1200, 460), (30, 300)], ids=["beside", "two-bands", "over-text"])
@pytest.mark.parametrize("pitch", [100, 200])
def test_a_blinking_ad_is_not_a_scroll(monkeypatch, pitch, at):
    """한자리에서 깜빡이는 작은 광고를 스크롤로 세면, 스크롤을 멈춰도 자동으로 끝나지 않는다."""
    page = sparse_page(pitch)

    def shot(y, lit):
        image = page.crop((0, y, 1800, y + 1000))
        draw = ImageDraw.Draw(image)
        draw.rectangle((*at, at[0] + 119, at[1] + 89), fill="white" if lit else (90, 90, 90), outline="black")
        return image

    assert len(scroll_frames(monkeypatch, [shot(0, 0), shot(0, 1)] * 300)) == 1
    steps = range(0, 2001, 100 + pitch // 7)
    frames = scroll_frames(monkeypatch, [shot(y, i % 2) for i, y in enumerate(steps)]
                           + [shot(steps[-1], 0), shot(steps[-1], 1)] * 300)
    assert len(frames) == len(steps)


def test_the_last_lines_beside_a_fixed_menu_are_scrolled_to_the_end(monkeypatch):
    """화면에 글이 몇 줄만 남으면 스크롤해도 한자리만 바뀐 것처럼 보인다. 그래도 끝까지 담는다."""
    page = Image.new("RGB", (1800, 2400), "white")
    draw = ImageDraw.Draw(page)
    rng = random.Random(1)
    for y in (*range(30, 1300, 60), 1700, 1725, 2380):
        for x in range(400, 560, 8):
            draw.rectangle((x, y + rng.randrange(6), x + 2, y + 8 + rng.randrange(8)), fill="black")

    def shot(y):
        image = page.crop((0, y, 1800, y + 1000))
        for top in range(40, 940, 30):
            ImageDraw.Draw(image).rectangle((20, top, 120, top + 10), fill="black")
        return image

    result = stitch_frames(scroll_frames(monkeypatch, [shot(y) for y in (*range(0, 1400, 60), 1400)]))
    assert result is not None and result.complete and result.image.height == page.height
