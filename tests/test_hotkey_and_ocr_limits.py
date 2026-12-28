"""단축키 설정 창, 단축키 조건, OCR 크기 한도, 진단 정보."""
import io
from types import SimpleNamespace

import pytest
from PIL import Image

from ssakkimchi import app as app_module
from ssakkimchi import hotkeys, logging_setup, ocr_engine
from ssakkimchi.dock import Dock


def _app_like(active=False):
    calls = []
    item = SimpleNamespace(_update_installing=False, _hotkey_dialog_open=True, calls=calls,
                           _recorder=SimpleNamespace(is_active=lambda: active),
                           _stop_recording=lambda: calls.append("stop"))
    for name in ("region_capture", "full_capture", "window_capture", "scroll_capture", "record_video",
                 "record_gif", "color_pick", "distance_measure", "ocr_capture"):
        setattr(item, f"start_{name}", lambda n=name: calls.append(n))
    return item


def _controller():
    return next(c for c in vars(app_module).values() if isinstance(c, type) and "_on_hotkey" in vars(c))


def test_hotkeys_do_nothing_while_their_settings_are_open():
    item = _app_like()
    _controller()._on_hotkey(item, "region")
    _controller()._on_hotkey(item, "record")
    assert item.calls == []
    item._hotkey_dialog_open = False
    _controller()._on_hotkey(item, "region")
    assert item.calls == ["region_capture"]


def test_a_running_recording_can_still_be_stopped():
    item = _app_like(active=True)
    _controller()._on_hotkey(item, "record")
    assert item.calls == ["stop"]


def test_hotkeys_do_not_open_a_blocked_screen_behind_a_modal_window(monkeypatch):
    toasts = []
    monkeypatch.setattr(app_module.Toast, "show_text", lambda text, **_k: toasts.append(text))
    monkeypatch.setattr(app_module.QApplication, "activeModalWidget", lambda: object())
    item = _app_like()
    item._hotkey_dialog_open = False
    for action in ("region", "window", "scroll", "record", "gif", "color", "distance", "ocr"):
        _controller()._on_hotkey(item, action)
    assert item.calls == [] and len(toasts) == 8
    _controller()._on_hotkey(item, "full")
    assert item.calls == ["full_capture"]


def test_closing_the_settings_turns_hotkeys_back_on(monkeypatch):
    seen = []
    item = SimpleNamespace(_settings_dialog=None, _current_hotkey_bindings=dict)

    class Dialog:
        Accepted = 1

        def __init__(self, *_):
            pass

        def exec(self):
            seen.append(item._hotkey_dialog_open)
            return 0

    monkeypatch.setattr(app_module, "HotkeyDialog", Dialog)
    _controller().open_hotkey_dialog(item)
    assert seen == [True] and item._hotkey_dialog_open is False


@pytest.mark.parametrize("combo", ["a", "1", "<space>", "<shift>+a", "<enter>", "+", "<backspace>"])
def test_typing_keys_need_ctrl_alt_or_win(combo):
    assert not hotkeys.is_registrable(combo)
    for modifier in ("<ctrl>", "<alt>", "<cmd>"):
        assert hotkeys.is_registrable(f"{modifier}+{combo}")


def test_tester_accepts_ctrl_with_a_letter(monkeypatch):
    """Windows는 Ctrl+S의 S를 제어 문자(\\x13)로 넘긴다. canonical을 거쳐야 S가 된다."""
    kb = hotkeys._pkb
    if kb is None:
        pytest.skip("pynput이 없음")

    class Listener:
        def __init__(self, on_press, on_release):
            pass

        def start(self):
            pass

        def stop(self):
            pass

        def canonical(self, key):
            return {"ctrl": kb.Key.ctrl, "\x13": kb.HotKey.parse("s")[0]}[key]

    monkeypatch.setattr(kb, "Listener", Listener)
    tester = hotkeys.HotkeyTester("<ctrl>+s")
    results = []
    tester.result.connect(results.append)
    assert tester.start()
    tester._on_press("\x13")
    tester._on_release("\x13")
    tester._on_press("ctrl")
    assert results == []
    tester._on_press("\x13")
    assert results == [True]


@pytest.mark.parametrize("size", [(3840, 400), (3840, 2160), (300, 6000), (200, 100), (9000, 1)])
def test_ocr_image_stays_inside_the_engine_limit(monkeypatch, size):
    monkeypatch.setattr(ocr_engine, "_max_side", lambda: 2600)
    monkeypatch.setattr(ocr_engine, "_qimage_to_pil", lambda image: image)
    result = Image.open(io.BytesIO(ocr_engine._preprocess_png(Image.new("RGB", size, "white"))))
    assert max(result.size) <= 2600 and min(result.size) >= 1
    if size == (200, 100):
        assert result.size == (800, 400)  # 작은 그림은 전처럼 키운다


def test_missing_ocr_language_is_explained(monkeypatch):
    async def no_language(_png):
        raise ocr_engine.NoOcrLanguage

    monkeypatch.setattr(ocr_engine, "_OCR_AVAILABLE", True)
    monkeypatch.setattr(ocr_engine, "_preprocess_png", lambda image: b"")
    monkeypatch.setattr(ocr_engine, "_ocr_async", no_language)
    worker = ocr_engine.OcrWorker(None)
    worker.isInterruptionRequested = lambda: False
    told = []
    worker.failed.connect(told.append)
    worker.run()
    assert len(told) == 1 and "언어" in told[0]


def test_recording_button_says_there_is_no_sound():
    assert "소리 없음" in next(i for i in Dock.ITEMS if i.key == "record").description


def test_diagnostics_show_the_real_folder_and_encoder(monkeypatch, tmp_path):
    from ssakkimchi import ffmpeg_runtime, settings
    monkeypatch.setattr(settings, "get_captures_dir", lambda: tmp_path / "그림")
    monkeypatch.setattr(ffmpeg_runtime, "find_ffmpeg", lambda: "ffmpeg.exe")
    monkeypatch.setattr(ffmpeg_runtime, "available_encoders", lambda: ("h264_nvenc", "h264_mf"))
    assert f"Captures: {tmp_path / '그림'}" in logging_setup.collect_diagnostics()
    assert "encoder candidates: h264_nvenc, h264_mf" in logging_setup.collect_diagnostics()
    assert "encoder: h264_mf (last recording)" in logging_setup.collect_diagnostics("h264_mf")
