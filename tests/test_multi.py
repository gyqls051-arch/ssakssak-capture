"""여러 모니터 영역 선택(혼합 배율·음수 좌표·세로)과 GIF 확대 금지."""
import subprocess
import time
from types import SimpleNamespace

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QCloseEvent, QColor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from conftest import ROOT
from ssakkimchi import app as app_module
from ssakkimchi import coords, recording, region_capture
from test_restart_state import home, launch  # noqa: F401

FFMPEG = ROOT / "bin" / "ffmpeg.exe"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class FakeScreen:
    def __init__(self, geometry, ratio, name):
        self._geometry = QRect(geometry)
        self._ratio = ratio
        self._name = name

    def geometry(self):
        return QRect(self._geometry)

    def availableGeometry(self):
        return QRect(self._geometry)

    def devicePixelRatio(self):
        return self._ratio

    def name(self):
        return self._name

    def intersects(self, rect):
        return self._geometry.intersects(rect)


def left_event(pos):
    return SimpleNamespace(button=lambda: Qt.LeftButton,
                           position=lambda: SimpleNamespace(toPoint=lambda: QPoint(*pos)))


def move_event(pos):
    return SimpleNamespace(position=lambda: SimpleNamespace(toPoint=lambda: QPoint(*pos)))


def right_event():
    return SimpleNamespace(button=lambda: Qt.RightButton)


def key_event(key):
    return SimpleNamespace(key=lambda: key)


def two_screens(monkeypatch):
    primary = FakeScreen(QRect(0, 0, 1920, 1080), 1.0, "primary")
    right = FakeScreen(QRect(1920, 0, 1707, 960), 1.5, "right")
    physical = {primary: QRect(0, 0, 1920, 1080), right: QRect(1920, 0, 2560, 1440)}
    install(monkeypatch, [primary, right], physical)
    return primary, right, physical


def install(monkeypatch, screens, physical):
    monkeypatch.setattr(QGuiApplication, "screens", staticmethod(lambda: list(screens)))
    monkeypatch.setattr(QGuiApplication, "primaryScreen", staticmethod(lambda: screens[0]))
    monkeypatch.setattr(QGuiApplication, "screenAt", staticmethod(
        lambda point: next((s for s in screens if s.geometry().contains(point)), screens[0])))
    monkeypatch.setattr(region_capture, "screen_physical_geometry", lambda s: QRect(physical[s]))
    monkeypatch.setattr(coords, "_physical_rect_for", lambda s: QRect(physical[s]) if s in physical else None)
    monkeypatch.setattr(coords, "_screen_pairs", lambda: [(s, QRect(physical[s])) for s in screens])


def install_grab(monkeypatch, physical, colors):
    calls = []

    def grab(region):
        calls.append(dict(region))
        image = QImage(region["width"], region["height"], QImage.Format_ARGB32)
        color = QColor("black")
        for screen, rect in physical.items():
            if rect.x() == region["left"] and rect.y() == region["top"]:
                color = colors.get(screen, color)
        image.fill(color)
        return image

    monkeypatch.setattr(region_capture, "grab_qimage", grab)
    return calls


def surface_for(overlay, screen):
    return next(s for s in overlay.surfaces() if s._screen is screen)


def test_overlay_covers_every_screen_and_captures_the_dragged_one(qapp, monkeypatch):
    primary, right, physical = two_screens(monkeypatch)
    colors = {primary: QColor("blue"), right: QColor("red")}
    calls = install_grab(monkeypatch, physical, colors)
    overlay = region_capture.RegionCaptureOverlay()
    selected, captured, cancelled = [], [], []
    overlay.region_selected.connect(lambda rect, screen: selected.append((QRect(rect), screen)))
    overlay.captured.connect(captured.append)
    overlay.cancelled.connect(lambda: cancelled.append(1))

    overlay.begin(freeze=True)
    surfaces = overlay.surfaces()
    assert len(surfaces) == 2
    for screen in (primary, right):
        surface = surface_for(overlay, screen)
        assert surface.isVisible()
        assert surface.geometry() == screen.geometry()
        assert surface._dpr == screen.devicePixelRatio()
    assert sorted((c["left"], c["top"], c["width"], c["height"]) for c in calls) == [
        (0, 0, 1920, 1080), (1920, 0, 2560, 1440)]

    target = surface_for(overlay, right)
    target.mousePressEvent(left_event((100, 100)))
    target.mouseMoveEvent(move_event((299, 299)))
    target.mouseReleaseEvent(left_event((299, 299)))

    assert selected == [(QRect(2020, 100, 200, 200), right)]
    assert len(captured) == 1 and (captured[0].width(), captured[0].height()) == (300, 300)
    assert captured[0].pixelColor(0, 0) == QColor("red")
    assert cancelled == []
    assert all(not surface.isVisible() for surface in surfaces)


def test_overlay_handles_negative_left_and_portrait_screens(qapp, monkeypatch):
    left = FakeScreen(QRect(-1920, 0, 1920, 1080), 1.0, "left")
    portrait = FakeScreen(QRect(0, 0, 1080, 1920), 1.0, "portrait")
    physical = {left: QRect(-1920, 0, 1920, 1080), portrait: QRect(0, 0, 1080, 1920)}
    install(monkeypatch, [left, portrait], physical)
    calls = install_grab(monkeypatch, physical, {})
    overlay = region_capture.RegionCaptureOverlay()
    selected, captured = [], []
    overlay.region_selected.connect(lambda rect, screen: selected.append((QRect(rect), screen)))
    overlay.captured.connect(captured.append)

    overlay.begin(freeze=True)
    surfaces = overlay.surfaces()
    assert len(surfaces) == 2
    for screen in (left, portrait):
        assert surface_for(overlay, screen).geometry() == screen.geometry()
    assert sorted((c["left"], c["top"]) for c in calls) == [(-1920, 0), (0, 0)]

    left_surface = surface_for(overlay, left)
    left_surface.mousePressEvent(left_event((100, 100)))
    left_surface.mouseReleaseEvent(left_event((399, 299)))
    assert selected == [(QRect(-1820, 100, 300, 200), left)]
    assert (captured[0].width(), captured[0].height()) == (300, 200)
    assert all(not s.isVisible() for s in surfaces)

    selected.clear()
    captured.clear()
    overlay.begin(freeze=True)
    portrait_surface = surface_for(overlay, portrait)
    portrait_surface.mousePressEvent(left_event((50, 60)))
    portrait_surface.mouseReleaseEvent(left_event((249, 459)))
    assert selected == [(QRect(50, 60, 200, 400), portrait)]
    assert (captured[0].width(), captured[0].height()) == (200, 400)
    assert all(not s.isVisible() for s in overlay.surfaces())


def test_any_screen_cancel_hides_every_screen(qapp, monkeypatch):
    primary, right, physical = two_screens(monkeypatch)
    install_grab(monkeypatch, physical, {})
    overlay = region_capture.RegionCaptureOverlay()
    cancelled, selected, captured = [], [], []
    overlay.cancelled.connect(lambda: cancelled.append(1))
    overlay.region_selected.connect(lambda *args: selected.append(args))
    overlay.captured.connect(captured.append)

    overlay.begin(freeze=True)
    surface_for(overlay, primary).mousePressEvent(right_event())
    assert cancelled == [1] and not any(s.isVisible() for s in overlay.surfaces())

    overlay.begin(freeze=True)
    left = surface_for(overlay, primary)
    left.mousePressEvent(left_event((10, 10)))
    surface_for(overlay, right).keyPressEvent(key_event(Qt.Key_Escape))
    assert cancelled == [1, 1] and not any(s.isVisible() for s in overlay.surfaces())
    assert selected == [] and captured == []


def test_drag_is_kept_inside_the_monitor_where_it_started(qapp, monkeypatch):
    primary, right, physical = two_screens(monkeypatch)
    calls = install_grab(monkeypatch, physical, {})
    overlay = region_capture.RegionCaptureOverlay()
    selected, captured = [], []
    overlay.region_selected.connect(lambda rect, screen: selected.append((QRect(rect), screen)))
    overlay.captured.connect(captured.append)

    overlay.begin(freeze=False)
    target = surface_for(overlay, primary)
    target.mousePressEvent(left_event((1800, 1000)))
    target.mouseMoveEvent(move_event((2600, 1300)))
    target.mouseReleaseEvent(left_event((2600, 1300)))

    assert selected == [(QRect(1800, 1000, 120, 80), primary)]
    assert calls[-1] == {"left": 1800, "top": 1000, "width": 120, "height": 80}
    assert (captured[0].width(), captured[0].height()) == (120, 80)
    assert all(not s.isVisible() for s in overlay.surfaces())


def test_begin_failure_cleans_every_window_and_frame(qapp, monkeypatch):
    primary, right, physical = two_screens(monkeypatch)
    calls = []

    def grab(region):
        calls.append(region)
        if len(calls) > 1:
            raise OSError("mss failed")
        image = QImage(region["width"], region["height"], QImage.Format_ARGB32)
        image.fill(QColor("white"))
        return image

    monkeypatch.setattr(region_capture, "grab_qimage", grab)
    overlay = region_capture.RegionCaptureOverlay()
    cancelled = []
    overlay.cancelled.connect(lambda: cancelled.append(1))

    overlay.begin(freeze=True)
    assert cancelled == [1]
    assert not overlay._filter_installed
    for surface in overlay.surfaces():
        assert not surface.isVisible()
        assert surface._frozen is None and surface._frozen_pm.isNull()
        assert surface._start is None and surface._end is None


def test_finish_failure_cleans_every_window_and_frame(qapp, monkeypatch):
    primary, right, physical = two_screens(monkeypatch)

    def grab(region):
        raise OSError("grab failed")

    monkeypatch.setattr(region_capture, "grab_qimage", grab)
    overlay = region_capture.RegionCaptureOverlay()
    cancelled = []
    overlay.cancelled.connect(lambda: cancelled.append(1))
    overlay.begin(freeze=False)
    target = surface_for(overlay, right)
    target.mousePressEvent(left_event((100, 100)))
    target.mouseReleaseEvent(left_event((299, 299)))

    assert cancelled == [1]
    assert not overlay._filter_installed
    for surface in overlay.surfaces():
        assert not surface.isVisible()
        assert surface._frozen is None and surface._frozen_pm.isNull()


def test_closing_one_window_closes_every_selection_window(qapp, monkeypatch):
    primary, right, physical = two_screens(monkeypatch)
    install_grab(monkeypatch, physical, {})
    overlay = region_capture.RegionCaptureOverlay()
    cancelled = []
    overlay.cancelled.connect(lambda: cancelled.append(1))
    overlay.begin(freeze=True)
    assert all(surface.isVisible() for surface in overlay.surfaces())

    QApplication.sendEvent(surface_for(overlay, right), QCloseEvent())

    assert cancelled == [1]
    assert not overlay._filter_installed
    for surface in overlay.surfaces():
        assert not surface.isVisible()
        assert surface._frozen is None and surface._frozen_pm.isNull()


def _launch_with_screens(launch, monkeypatch):  # noqa: F811
    app = launch()
    primary = FakeScreen(QRect(0, 0, 1920, 1080), 1.0, "primary")
    right = FakeScreen(QRect(1920, 0, 1707, 960), 1.5, "right")
    physical = {primary: QRect(0, 0, 1920, 1080), right: QRect(1920, 0, 2560, 1440)}
    install(monkeypatch, [primary, right], physical)
    install_grab(monkeypatch, physical, {})
    return app, primary, right


def test_hotkey_starts_region_selection_on_all_screens(launch, monkeypatch):  # noqa: F811
    app, primary, right = _launch_with_screens(launch, monkeypatch)
    delivered = []
    monkeypatch.setattr(app, "_on_region_captured", delivered.append)

    app._on_hotkey("region")
    assert pump_app(app, lambda: app._shared_region_overlay.isVisible(), 2)
    overlay = app._shared_region_overlay
    assert len(overlay.surfaces()) == 2
    target = surface_for(overlay, right)
    target.mousePressEvent(left_event((100, 100)))
    target.mouseReleaseEvent(left_event((299, 299)))
    assert len(delivered) == 1 and (delivered[0].width(), delivered[0].height()) == (300, 300)


def pump_app(app, until, seconds=2):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    return until()


@pytest.mark.parametrize("mode,expected_mode", [("record", "mp4"), ("gif", "gif")])
def test_recording_region_picker_covers_all_screens(launch, monkeypatch, mode, expected_mode):  # noqa: F811
    app, primary, right = _launch_with_screens(launch, monkeypatch)
    started = []
    monkeypatch.setattr(app._recorder, "start", lambda region, mode: started.append((region, mode)) or "stop")
    app._on_hotkey(mode)
    assert pump_app(app, lambda: app._shared_region_overlay.isVisible(), 2)
    overlay = app._shared_region_overlay
    assert len(overlay.surfaces()) == 2
    target = surface_for(overlay, right)
    target.mousePressEvent(left_event((100, 100)))
    target.mouseReleaseEvent(left_event((299, 299)))
    assert len(started) == 1
    region, got_mode = started[0]
    assert (region.x, region.y, region.width, region.height) == (2070, 150, 300, 300)
    assert got_mode == expected_mode
    assert all(not s.isVisible() for s in overlay.surfaces())


def test_ocr_region_picker_covers_all_screens(launch, monkeypatch):  # noqa: F811
    app, primary, right = _launch_with_screens(launch, monkeypatch)
    monkeypatch.setattr(app_module, "ocr_available", lambda: True)
    captured = []
    monkeypatch.setattr(app, "_on_ocr_region_picked", captured.append)
    app._on_hotkey("ocr")
    assert pump_app(app, lambda: app._shared_region_overlay.isVisible(), 2)
    overlay = app._shared_region_overlay
    assert len(overlay.surfaces()) == 2
    target = surface_for(overlay, right)
    target.mousePressEvent(left_event((100, 100)))
    target.mouseReleaseEvent(left_event((299, 299)))
    assert len(captured) == 1 and (captured[0].width(), captured[0].height()) == (300, 300)
    assert all(not s.isVisible() for s in overlay.surfaces())


def test_recording_still_blocks_selection_that_would_be_filmed_on_any_screen(launch, monkeypatch):  # noqa: F811
    app, primary, right = _launch_with_screens(launch, monkeypatch)
    monkeypatch.setattr(app._recorder, "is_active", lambda: True)
    monkeypatch.setattr(app._recorder, "is_saving", lambda: False)
    monkeypatch.setattr(app_module, "exclude_from_capture", lambda _w: False)
    monkeypatch.setattr(app_module, "active_screen_info", lambda: (right, right.geometry(), 1.5))
    app._record_region_rect = primary.geometry().adjusted(10, 10, -10, -10)
    app._on_hotkey("region")
    pump_app(app, lambda: app._shared_region_overlay.isVisible(), 0.4)
    assert not any(s.isVisible() for s in app._shared_region_overlay.surfaces())
    assert "녹화에 찍히므로" in app.toasts[-1]

    # 녹화 영역이 어느 화면에도 걸리지 않으면 예전처럼 연다.
    app._record_region_rect = QRect(90000, 0, 100, 100)
    app._on_hotkey("region")
    assert pump_app(app, lambda: app._shared_region_overlay.isVisible(), 2)
    assert len(app._shared_region_overlay.surfaces()) == 2
    app._shared_region_overlay._cancel()
    assert not any(s.isVisible() for s in app._shared_region_overlay.surfaces())


@pytest.mark.parametrize("mode", ["region", "ocr", "scroll"])
def test_recording_does_not_show_selection_on_a_monitor_that_cannot_be_excluded(launch, monkeypatch, mode):  # noqa: F811
    app, primary, right = _launch_with_screens(launch, monkeypatch)
    monkeypatch.setattr(app._recorder, "is_active", lambda: True)
    monkeypatch.setattr(app._recorder, "is_saving", lambda: False)
    if mode == "ocr":
        monkeypatch.setattr(app_module, "ocr_available", lambda: True)
    shared = app._shared_region_overlay

    def fake_exclude(widget):
        return widget is shared

    monkeypatch.setattr(app_module, "exclude_from_capture", fake_exclude)
    monkeypatch.setattr(region_capture, "exclude_from_capture", fake_exclude)
    app._record_region_rect = right.geometry()
    app._on_hotkey(mode)
    assert pump_app(app, lambda: shared.isVisible(), 2)
    assert shared.isVisible()
    assert not surface_for(shared, right).isVisible()
    assert surface_for(shared, right)._frozen is None
    shared._cancel()
    assert not any(surface.isVisible() for surface in shared.surfaces())


def test_app_quit_hides_selection_windows_and_frames(launch, monkeypatch):  # noqa: F811
    app, primary, right = _launch_with_screens(launch, monkeypatch)
    app._on_hotkey("region")
    assert pump_app(app, lambda: app._shared_region_overlay.isVisible(), 2)
    overlay = app._shared_region_overlay
    app.quit()
    assert not any(surface.isVisible() for surface in overlay.surfaces())
    for surface in overlay.surfaces():
        assert surface._frozen is None and surface._frozen_pm.isNull()


@pytest.mark.skipif(not FFMPEG.is_file(), reason="번들 ffmpeg 없음")
@pytest.mark.parametrize("size,expected", [((330, 130), (330, 130)), ((960, 540), (720, 405))])
def test_gif_does_not_upscale_small_regions(tmp_path, size, expected):
    src = tmp_path / "src.mp4"
    subprocess.run(
        [str(FFMPEG), "-v", "error", "-y", "-f", "lavfi",
         "-i", f"testsrc2=s={size[0]}x{size[1]}:r=12", "-t", "0.4", "-c:v", "mpeg4", str(src)],
        check=True, timeout=60, creationflags=CREATE_NO_WINDOW,
    )
    gif = tmp_path / "out.gif"
    worker = recording._GifConvertWorker(
        str(FFMPEG), src, tmp_path / "palette.png", gif, lambda path: path)
    error, _whole = worker._convert()
    assert error == ""
    with Image.open(gif) as image:
        assert image.size == expected
