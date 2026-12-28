"""진짜 Windows에서 써 보고 찾은 문제."""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QRect

from ssakkimchi import capture_core, region_capture


@pytest.mark.parametrize("start, end", [((40, 30), (440, 330)), ((440, 330), (40, 30)),
                                        ((440, 30), (40, 330)), ((40, 330), (440, 30))])
def test_region_is_the_same_whichever_way_it_is_dragged(qapp, start, end):
    overlay = region_capture.RegionCaptureOverlay()
    overlay._start, overlay._end = QPoint(*start), QPoint(*end)
    assert overlay._selection_rect() == QRect(40, 30, 401, 301)


def test_screen_pixels_are_opaque(monkeypatch):
    """화면을 읽은 그림의 넷째 바이트가 0인 곳이 붙여 넣은 그림에서 사라졌다."""
    shot = SimpleNamespace(bgra=bytes([10, 20, 30, 0] * 4), width=2, height=2)
    image = capture_core.grab_qimage({}, SimpleNamespace(grab=lambda _region: shot))
    assert not image.hasAlphaChannel()
    color = image.pixelColor(1, 1)
    assert (color.red(), color.green(), color.blue(), color.alpha()) == (30, 20, 10, 255)
