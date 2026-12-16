import pytest

from conftest import ROOT
from ssakkimchi import ffmpeg_runtime as runtime
from ssakkimchi import recording

ORDER = ("h264_nvenc", "h264_qsv", "h264_amf", "h264_mf", "libopenh264", "mpeg4")


def test_order_skips_gpl_encoders(monkeypatch):
    listing = "\n".join(f" V....D {name} x" for name in ("libx264", "libx265", *reversed(ORDER)))
    monkeypatch.setattr(runtime, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(runtime, "_list_encoders", lambda _path: listing)
    monkeypatch.setattr(runtime, "_CACHED_ENCODERS", None)
    assert runtime.available_encoders() == ORDER


@pytest.mark.parametrize("name", ORDER)
def test_arguments_use_the_selected_encoder(name):
    args = runtime.encoder_args(name)
    assert args[:2] == ["-c:v", name]
    assert "xvid" not in args


def test_no_gpl_encoder_in_commands():
    for path in (ROOT / "ssakkimchi").glob("*.py"):
        for quote in "'\"":
            assert f"{quote}libx26" not in path.read_text(encoding="utf-8"), path.name


class DeadProcess:
    returncode, pid = 1, 0

    def poll(self):
        return 1


def test_early_death_walks_through_every_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(recording, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(recording, "available_encoders", lambda: ORDER)
    monkeypatch.setattr(recording, "captures_dir", lambda: tmp_path)
    monkeypatch.setattr(recording, "_ascii_workspace_if_needed", lambda _d: None)
    monkeypatch.setattr(recording, "_job_assign_pid", lambda _pid: None)
    monkeypatch.setattr(recording, "crash_safe_args", lambda _f: ())
    used = []
    def popen(cmd, **_kwargs):
        used.append(cmd[cmd.index("-c:v") + 1])
        return DeadProcess()
    monkeypatch.setattr(recording.subprocess, "Popen", popen)
    controller, errors = recording.RecordingController(), []
    controller.failed.connect(lambda message, _kept: errors.append(message))
    assert controller.start(recording.RecordRegion(0, 0, 64, 64)) is None
    for _ in range(10):
        controller._on_tick()
    controller._tick.stop()
    assert tuple(used) == ORDER
    assert len(errors) == 1 and not controller.is_active()
