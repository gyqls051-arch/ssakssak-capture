"""공개 전 검토(2026-12-16)에서 나온 항목."""
import hashlib
import json
import shutil
import struct

import pytest
from PySide6.QtCore import QRect

import check_versions
from conftest import ROOT
from ssakkimchi import app as app_module
from ssakkimchi import recording
from ssakkimchi import recording_journal as journal
from ssakkimchi import region_capture
from ssakkimchi.threads import any_unfinished
from ssakkimchi.version import VERSION
from test_encoder_restart import run
from test_restart_state import home, launch, pump  # noqa: F401 (pytest fixture)
from test_review_blockers import FFMPEG, decoded_seconds, ffmpeg, needs_ffmpeg, recorder  # noqa: F401 (pytest fixture)


def box(kind, body=b""):
    return struct.pack(">I4s", 8 + len(body), kind) + body


HEADER = box(b"ftyp", b"isom" * 6) + box(b"free") + box(b"free", bytes(32))


@pytest.fixture
def kill_at(monkeypatch, recorder):  # noqa: F811
    """n번째로 띄운 녹화를 정한 시각(초)에 강제로 끝낸다. 파일을 마무리할 틈이 없다."""
    def plan(*limits, encoders=("libopenh264", "mpeg4")):
        real, left = recording.subprocess.Popen, list(limits)

        def popen(cmd, **kwargs):
            proc = real(cmd, **kwargs)
            if "gdigrab" in cmd and left:
                import threading
                threading.Timer(left.pop(0), proc.kill).start()
            return proc

        monkeypatch.setattr(recording.subprocess, "Popen", popen)
        monkeypatch.setattr(recording, "available_encoders", lambda: encoders)
    return plan


def is_normal_mp4(path, seconds):
    """길이가 적혀 있고 조각이 아닌, 끝까지 풀리는 MP4."""
    return recording._mp4_seconds(path) >= seconds and decoded_seconds(path) >= seconds


# --- 1. 인코더가 일찍 꺼짐 ---

@needs_ffmpeg
def test_header_only_piece_is_not_counted(recorder, kill_at, qapp):  # noqa: F811
    kill_at(0.15)
    kind, path = run(recorder, qapp, "mp4", 4)
    assert kind == "finished" and recorder.earlier_videos == recorder.broken_videos == []
    assert list(recorder.captures.iterdir()) == [path] and journal.load() == []


@needs_ffmpeg
@pytest.mark.parametrize("mode", ["mp4", "gif"])
def test_piece_before_the_restart_is_made_playable(recorder, kill_at, qapp, mode):  # noqa: F811
    kill_at(1.9)
    kind, path = run(recorder, qapp, mode, 5)
    assert kind == "finished"
    earlier, = recorder.earlier_videos
    assert is_normal_mp4(earlier, 0.9) and "partial" not in earlier.name
    assert sorted(recorder.captures.iterdir()) == sorted([earlier, path]) and journal.load() == []


@needs_ffmpeg
def test_unplayable_piece_is_kept_and_told_apart(recorder, launch, monkeypatch, qapp):  # noqa: F811
    junk = HEADER + box(b"moov", b"broken") + box(b"mdat", b"not a video" * 900)
    recorder._open_session("mp4", recorder.captures, recorder.captures)
    recorder._mp4_path.write_bytes(junk)
    assert recorder._use_a_fresh_file()
    recorder._fail("녹화 실패")
    assert pump(qapp, lambda: recorder.events, 20)
    assert recorder.events == [("failed", None)] and recorder.earlier_videos == []
    broken, = recorder.broken_videos
    assert broken.read_bytes() == junk and "damaged" in broken.name
    assert list(recorder.captures.iterdir()) == [broken] and journal.load() == []

    app = launch()
    app._recorder.broken_videos = [broken]
    for tell in (lambda: app._on_recording_failed("녹화 실패"),
                 lambda: app._on_recording_finished(recorder.captures / "b.mp4", "mp4")):
        tell()
        assert "열리지 않는 조각" in app.toasts[-1] and str(broken) in app.toasts[-1]
        assert "녹화한 영상은 남겨" not in app.toasts[-1] and "영상이 2개" not in app.toasts[-1]


@pytest.mark.parametrize("data,empty", [
    (b"", True), (HEADER, True), (HEADER + box(b"moov", bytes(900)), True), (HEADER + box(b"mdat"), True),
    (HEADER + box(b"mdat", b"x"), False), (HEADER + b"\0\0", False), (HEADER + box(b"abcd"), False),
    (HEADER + struct.pack(">I4s", 5000, b"moov"), False), (box(b"free", bytes(5000)), False),
    (b"my own notes, not a video", False),
])
def test_only_a_known_empty_header_counts_as_nothing(tmp_path, data, empty):
    path = tmp_path / "a.mp4"
    path.write_bytes(data)
    assert recording._has_no_video(path) is empty


# --- 2. 한참 녹화하다 끊김 ---

@needs_ffmpeg
@pytest.mark.parametrize("folder", ["captures", "캡처"])
def test_recording_that_stops_by_itself_is_repacked(recorder, kill_at, monkeypatch, tmp_path, qapp, folder):  # noqa: F811
    captures = tmp_path / folder
    captures.mkdir(exist_ok=True)
    monkeypatch.setattr(recording, "captures_dir", lambda: captures)
    kill_at(6.2, encoders=("mpeg4",))
    rescuing = []
    recorder.rescuing.connect(lambda: rescuing.append(recorder.is_saving() or recorder.is_active()))
    assert recorder.start(recording.RecordRegion(0, 0, 320, 240), mode="mp4") is None
    assert pump(qapp, lambda: recorder.events, 30)
    kind, kept = recorder.events[0]
    assert kind == "failed" and is_normal_mp4(kept, 4.9) and len(rescuing) == 1
    assert list(captures.iterdir()) == [kept] and journal.load() == []
    assert not list(tmp_path.glob("ssakkimchi_work/*"))


@needs_ffmpeg
def test_failed_repack_is_tried_again_next_time(recorder, kill_at, monkeypatch, qapp):  # noqa: F811
    kill_at(3.2, encoders=("mpeg4",))
    real = recording._run_check
    monkeypatch.setattr(recording, "_run_check", lambda *a: None if "copy" in a else real(*a))
    assert recorder.start(recording.RecordRegion(0, 0, 320, 240), mode="mp4") is None
    assert pump(qapp, lambda: recorder.events, 30)
    kind, kept = recorder.events[0]
    assert kind == "failed" and kept.is_file() and recorder.unfinished_videos == [kept]
    assert list(recorder.captures.iterdir()) == [kept]  # 만들다 만 파일은 남기지 않는다
    session, = journal.load()
    assert session.files == [kept]

    monkeypatch.setattr(recording, "_run_check", real)
    (path, state), = recording.recover_sessions([session])
    assert state == "whole" and is_normal_mp4(path, 1.9)
    assert list(recorder.captures.iterdir()) == [path] and journal.load() == []


@needs_ffmpeg
def test_source_stays_when_the_repacked_file_cannot_be_placed(recorder, kill_at, monkeypatch, qapp):  # noqa: F811
    kill_at(3.2, encoders=("mpeg4",))
    monkeypatch.setattr(recording.os, "rename", lambda *a: (_ for _ in ()).throw(PermissionError("locked")))
    assert recorder.start(recording.RecordRegion(0, 0, 320, 240), mode="mp4") is None
    assert pump(qapp, lambda: recorder.events, 30)
    _kind, kept = recorder.events[0]
    assert list(recorder.captures.iterdir()) == [kept] and decoded_seconds(kept) > 1.9
    assert [s.files for s in journal.load()] == [[kept]] and recorder.unfinished_videos == [kept]


@needs_ffmpeg
@pytest.mark.parametrize("finished", [True, False])
def test_video_that_cannot_be_checked_is_not_called_broken(recorder, monkeypatch, tmp_path, qapp, finished):  # noqa: F811
    """ffmpeg를 돌리지 못하면 열리는지 알 수 없다. 열리지 않는 조각이라고 하지 않는다."""
    recorder._open_session("mp4", recorder.captures, recorder.captures)
    flags = [] if finished else ["-movflags", "+frag_keyframe+empty_moov+default_base_moof"]
    ffmpeg("-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30", "-t", "3", "-c:v", "mpeg4", *flags, recorder._mp4_path)
    data = recorder._mp4_path.read_bytes()
    with monkeypatch.context() as m:
        m.setattr(recording.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(OSError("blocked")))
        recorder._fail("녹화 실패")
        assert pump(qapp, lambda: recorder.events, 15)
    _kind, kept = recorder.events[0]
    assert kept.read_bytes() == data and recorder.broken_videos == []
    assert recorder.unfinished_videos == ([] if finished else [kept])
    assert [s.files for s in journal.load()] == ([] if finished else [[kept]])


@needs_ffmpeg
def test_quitting_while_repacking_keeps_the_video(recorder, kill_at, monkeypatch, qapp):  # noqa: F811
    kill_at(3.2, encoders=("mpeg4",))
    assert recorder.start(recording.RecordRegion(0, 0, 320, 240), mode="mp4") is None
    assert pump(qapp, lambda: recorder._mover is not None, 15)
    recorder.cancel()
    # 실제로는 앱이 꺼지며 이 일도 끝난다. 시험은 한 프로세스라서 다음 실행과 겹치지 않게 기다린다.
    assert pump(qapp, lambda: not any_unfinished(), 30)
    found = recording.recover_sessions(journal.load())
    assert len(found) == 1 and is_normal_mp4(found[0][0], 1.9)
    assert list(recorder.captures.iterdir()) == [found[0][0]]


@needs_ffmpeg
def test_header_only_leftover_is_cleared_quietly(recorder):  # noqa: F811
    recorder._open_session("mp4", recorder.captures, recorder.captures)
    recorder._mp4_path.write_bytes(HEADER)
    assert recording.recover_sessions(journal.load()) == []
    assert list(recorder.captures.iterdir()) == [] and journal.load() == []


# --- 4. 녹화 중 영역 선택 ---

def test_region_overlay_is_kept_out_of_recordings(qapp, monkeypatch):
    hidden = []
    monkeypatch.setattr(region_capture, "exclude_from_capture", hidden.append)
    overlay = region_capture.RegionCaptureOverlay()
    assert hidden == [overlay]


STARTS = ["start_region_capture", "start_window_capture", "start_scroll_capture", "start_ocr_capture",
          "start_distance_measure", "start_color_pick"]


@pytest.fixture
def filming(launch, monkeypatch):  # noqa: F811
    app = launch()
    monkeypatch.setattr(app._recorder, "is_active", lambda: True)
    monkeypatch.setattr(app_module, "ocr_available", lambda: True)
    app._record_region_rect = app._dock.screen().geometry().adjusted(10, 10, -10, -10)
    opened = []
    monkeypatch.setattr(app._window_session, "begin", lambda: opened.append("window"))
    monkeypatch.setattr(app._distance_overlay, "begin", lambda: opened.append("distance"))
    monkeypatch.setattr(app._color_overlay, "begin", lambda: opened.append("color"))
    monkeypatch.setattr(app, "_begin_shared_overlay", opened.append)
    return app, opened


@pytest.mark.parametrize("start", STARTS)
def test_selection_is_not_opened_where_it_would_be_filmed(filming, monkeypatch, qapp, start):
    app, opened = filming
    monkeypatch.setattr(app_module, "exclude_from_capture", lambda _w: False)
    app._dock._buttons["color"].setChecked(True)
    getattr(app, start)()
    pump(qapp, seconds=.3)
    assert opened == [] and "녹화에 찍히므로" in app.toasts[-1]
    assert start != "start_color_pick" or not app._dock._buttons["color"].isChecked()


@pytest.mark.parametrize("why", ["hidden", "other screen", "not recording"])
def test_selection_opens_where_it_cannot_be_filmed(filming, monkeypatch, qapp, why):
    app, opened = filming
    monkeypatch.setattr(app_module, "exclude_from_capture", lambda _w: why == "hidden")
    if why == "other screen":
        app._record_region_rect = QRect(90000, 0, 100, 100)
    elif why == "not recording":
        monkeypatch.setattr(app._recorder, "is_active", lambda: False)
    app.start_region_capture()
    assert pump(qapp, lambda: opened, 2) and opened == ["region"]


# --- 5. 트레이 메뉴의 단축키 ---

def tray_text(app):
    return [a.text() for a in app._tray._menu.actions() if a.text()]


def test_tray_follows_the_hotkeys(launch, monkeypatch):  # noqa: F811
    app = launch()
    assert "부분 캡처\tAlt+1" in tray_text(app) and "GIF 녹화 (시작/정지)\tAlt+9" in tray_text(app)
    changed = {**app._current_hotkey_bindings(), "region": "<ctrl>+<shift>+q", "color": "", "gif": "<nonsense>"}
    monkeypatch.setattr(app_module.HotkeyDialog, "exec", lambda self: app_module.HotkeyDialog.Accepted)
    monkeypatch.setattr(app_module.HotkeyDialog, "result_bindings", lambda self: changed)
    app.open_hotkey_dialog()
    texts = tray_text(app)
    assert "부분 캡처\tCtrl+Shift+Q" in texts and "색 추출" in texts
    assert "화면 녹화 (시작/정지)\tAlt+8" in texts and "GIF 녹화 (시작/정지)" in texts
    app.take_over_prtsc_key()
    assert "부분 캡처\tPrint" in tray_text(app)
    app.release_prtsc_key()
    assert "부분 캡처\tPrint" not in tray_text(app)


# --- 6. 포장 ---

def test_nothing_internal_is_packed():
    """assets는 폴더째 들어간다. 쓰는 파일과 라이선스만 둔다."""
    packed = {p.relative_to(ROOT / "assets").as_posix() for p in (ROOT / "assets").rglob("*") if p.is_file()}
    assert packed == {"brand/app.ico", "brand/app.png", "brand/app.svg", "brand/character.png",
                      "fonts/LICENSE.txt", "fonts/PretendardVariable.ttf", "promo/popup_exit.png"}


# --- 7. 버전 ---

@pytest.fixture
def sources(tmp_path):
    for name in ("ssakkimchi/version.py", "ssakkimchi/tokens.py", "tools/installer.iss", "installer_common.iss",
                 "tools/package.py", "version_info.txt", "version.json", ".github/workflows/release.yml"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)

    def change(name, old, new, count=-1):
        path = tmp_path / name
        text = path.read_text(encoding="utf-8")
        assert old in text
        path.write_text(text.replace(old, new, count), encoding="utf-8")

    change.root = tmp_path
    return change


TUPLE = VERSION.replace(".", ", ")
EVERY_PLACE = [("ssakkimchi/version.py", VERSION, "9.9.9"), ("tools/installer.iss", VERSION, "9.9.9"),
               ("version_info.txt", f"filevers=({TUPLE}", "filevers=(9, 9, 9"),
               ("version_info.txt", f"prodvers=({TUPLE}", "prodvers=(9, 9, 9"),
               ("version_info.txt", f"'FileVersion','{VERSION}'", "'FileVersion','9.9.9'"),
               ("version_info.txt", f"'ProductVersion','{VERSION}'", "'ProductVersion','9.9.9'")]


def test_this_source_is_consistent():
    assert check_versions.problems(tag=f"v{VERSION}") == []


def test_draft_without_hash_is_only_valid_for_its_own_tag(sources, monkeypatch):
    tag = f"v{VERSION}"
    path = sources.root / "version.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(latest_version=VERSION, release_tag=tag)
    data.pop("sha256", None)
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert any("sha256" in problem for problem in check_versions.problems(sources.root))
    assert any("sha256" in problem for problem in check_versions.problems(sources.root, tag="v9.9.9"))
    assert check_versions.problems(sources.root, tag=tag) == []

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    assert any("sha256" in problem for problem in check_versions.problems(sources.root))
    monkeypatch.setenv("GITHUB_REF", f"refs/tags/{tag}")
    assert check_versions.problems(sources.root) == []
    assert any("sha256" in problem for problem in check_versions.problems(sources.root, tag=""))

    path.write_text(json.dumps({**data, "sha256": ""}), encoding="utf-8")
    assert any("sha256" in problem for problem in check_versions.problems(sources.root, tag=tag))


@pytest.mark.parametrize("missed", range(len(EVERY_PLACE)))
def test_one_missed_place_is_found(sources, missed):
    path = sources.root / "version.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, "sha256": "0" * 64}), encoding="utf-8")
    for i, place in enumerate(EVERY_PLACE):
        if i != missed:
            sources(*place)
    assert check_versions.problems(sources.root)
    sources(*EVERY_PLACE[missed])
    assert check_versions.problems(sources.root) == []  # version.json은 공개 전까지 예전 값이 맞다
    assert check_versions.problems(sources.root, tag="v9.9.9") == []
    assert check_versions.problems(sources.root, tag=f"v{VERSION}")


def test_published_version_json_must_match_the_installer(sources):
    for place in EVERY_PLACE:
        sources(*place)
    setup = sources.root / "Setup_SsakKimchiCapture_9.9.9.exe"
    setup.write_bytes(b"MZ new")
    old = json.loads((sources.root / "version.json").read_text(encoding="utf-8"))
    good = {**old, "latest_version": "9.9.9", "release_tag": "v9.9.9",
            "sha256": hashlib.sha256(b"MZ new").hexdigest()}
    for data in (old, {**good, "latest_version": old["latest_version"]},
                 {**good, "release_tag": old["release_tag"]}, {**good, "sha256": "0" * 64},
                 {key: value for key, value in good.items() if key != "sha256"}):
        (sources.root / "version.json").write_text(json.dumps(data), encoding="utf-8")
        assert check_versions.problems(sources.root, setup=setup, tag="v9.9.9")
    (sources.root / "version.json").write_text(json.dumps(good), encoding="utf-8")
    assert check_versions.problems(sources.root, setup=setup) == []


def test_announcing_before_the_source_is_raised_is_found(sources):
    sources("version.json", f'"latest_version": "{json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["latest_version"]}"',
            '"latest_version": "9.9.9"')
    assert check_versions.problems(sources.root)
