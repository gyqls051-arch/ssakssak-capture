"""진짜 Windows에서 써 보고 찾은 문제."""
import time
from types import SimpleNamespace

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QRect

from ssakkimchi import capture_core, hotkeys, recording, region_capture, scroll_capture
from test_review_blockers import FFMPEG, needs_ffmpeg


@pytest.mark.parametrize("start, end", [((40, 30), (440, 330)), ((440, 330), (40, 30)),
                                        ((440, 30), (40, 330)), ((40, 330), (440, 30))])
def test_region_is_the_same_whichever_way_it_is_dragged(qapp, start, end):
    overlay = region_capture.RegionCaptureOverlay()
    overlay._start, overlay._end = QPoint(*start), QPoint(*end)
    assert overlay._selection_rect() == QRect(40, 30, 401, 301)


def test_captured_pictures_have_no_alpha_channel():
    """투명도가 있는 형식이면 클립보드에서 CF_DIBV5를 읽는 프로그램에 다른 그림이 붙었다."""
    scrolled = scroll_capture.ScrollCaptureController._pil_to_qimage(Image.new("RGB", (3, 2), (30, 20, 10)))
    assert not scrolled.hasAlphaChannel() and scrolled.pixelColor(2, 1).getRgb() == (30, 20, 10, 255)
    shot = SimpleNamespace(bgra=bytes([10, 20, 30, 0] * 4), width=2, height=2)
    image = capture_core.grab_qimage({}, SimpleNamespace(grab=lambda _region: shot))
    assert not image.hasAlphaChannel()
    color = image.pixelColor(1, 1)
    assert (color.red(), color.green(), color.blue(), color.alpha()) == (30, 20, 10, 255)



def test_a_modifier_released_on_the_secure_desktop_is_not_held(qapp, monkeypatch):
    """Ctrl+Alt+Del 화면에서 뗀 Alt는 pynput에 전해지지 않는다. 그 뒤 1만 눌러도 캡처가 열렸다."""
    made = []

    class Listener:
        def __init__(self, mapping, win32_event_filter):
            self.mapping, self.filter = mapping, win32_event_filter
            made.append(self)

        def start(self):
            pass

        stop = start

    monkeypatch.setattr(hotkeys._pkb, "GlobalHotKeys", Listener)
    down = set()
    monkeypatch.setattr(hotkeys, "_modifiers_down", lambda: set(down))
    manager, seen = hotkeys.HotkeyManager(), []
    manager.triggered.connect(seen.append)
    assert manager.start({"region": "<alt>+1", "full": "<print_screen>"})
    listener = made[0]

    def press(vk, message=0x0104):
        assert listener.filter(message, SimpleNamespace(vkCode=vk)) is True

    press(0x31, 0x0100)  # pynput은 Alt가 아직 눌린 줄 알고 Alt+1을 알린다
    listener.mapping["<alt>+1"]()
    assert seen == []
    down.add("alt")
    press(0x31)
    down.clear()  # 처리하기 전에 Alt를 떼도 누른 순간을 기준으로 한다
    press(0x31, 0x0105)
    listener.mapping["<alt>+1"]()
    press(0xA4)  # 1을 누른 채 Alt를 나중에 눌러도 된다
    listener.mapping["<alt>+1"]()
    press(0x2C, 0x0100)
    listener.mapping["<print_screen>"]()
    assert seen == ["region", "region", "full"]
    manager.stop()


def test_dead_hardware_encoders_are_found_while_the_region_is_picked(qapp, monkeypatch):
    """그래픽 카드 인코더가 없는 PC에서 앱을 켠 뒤 첫 녹화의 앞 1.6초가 빠졌다."""
    tried = []

    def works(_ffmpeg, encoder):
        tried.append(encoder)
        return encoder == "h264_qsv"

    monkeypatch.setattr(recording, "find_ffmpeg", lambda: "ffmpeg.exe")
    monkeypatch.setattr(recording, "available_encoders", lambda: ("h264_nvenc", "h264_qsv", "h264_amf", "h264_mf", "mpeg4"))
    monkeypatch.setattr(recording, "_encoder_works", works)
    item = recording.RecordingController()
    item.check_encoders()
    item.check_encoders()
    deadline = time.monotonic() + 5
    while (len(tried) < 3 or len(item._failed_encoders) < 2) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert sorted(tried) == ["h264_amf", "h264_nvenc", "h264_qsv"]
    assert item._failed_encoders == {"h264_nvenc", "h264_amf"}


@needs_ffmpeg
def test_encoder_check_tells_working_from_broken(monkeypatch):
    assert recording._encoder_works(str(FFMPEG), "mpeg4")
    monkeypatch.setattr(recording, "encoder_args", lambda _e: ["-c:v", "no_such_encoder"])
    assert not recording._encoder_works(str(FFMPEG), "h264_nvenc")
