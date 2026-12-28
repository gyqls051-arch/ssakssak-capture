"""진짜 Windows에서 써 보고 찾은 문제."""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QRect

from ssakkimchi import hotkeys, region_capture


@pytest.mark.parametrize("start, end", [((40, 30), (440, 330)), ((440, 330), (40, 30)),
                                        ((440, 30), (40, 330)), ((40, 330), (440, 30))])
def test_region_is_the_same_whichever_way_it_is_dragged(qapp, start, end):
    overlay = region_capture.RegionCaptureOverlay()
    overlay._start, overlay._end = QPoint(*start), QPoint(*end)
    assert overlay._selection_rect() == QRect(40, 30, 401, 301)
