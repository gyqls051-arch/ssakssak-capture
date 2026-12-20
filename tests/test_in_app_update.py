"""앱 안 업데이트(설치판 + 공개키 + 서명된 목록)의 화면 연결을 확인한다. 실제 내려받기·설치는 하지 않는다."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QMessageBox

import publisher_update as pu
import update_controller as uc
import update_product
from conftest import ROOT
from test_restart_state import home, launch  # noqa: F401
from ssakkimchi import app as app_module
from ssakkimchi import update_dialog
from ssakkimchi.app import SsakKimchiApp
from ssakkimchi.version import VERSION

LATEST = "9.9.9"
NEW_VERSION = {
    "kind": "new_version",
    "latest": LATEST,
    "release_tag": f"v{LATEST}",
    "message": f"새 버전 v{LATEST}이 있습니다.",
    "release_notes": "새 기능",
    "manual_url": "https://github.com/gyqls051-arch/ssakssak-capture/releases/latest",
}
RELEASES = "https://github.com/gyqls051-arch/ssakssak-capture/releases/latest"
MACRO = ROOT.parent.parent / "macro-chord" / "macro"


class FakeSession:
    """UpdateSession 대신: 받기·설치를 시작했는지만 기록한다."""

    def __init__(self, state="idle", info=None):
        self.state, self.info = state, dict(info or {})
        self.started, self.installed, self.cancelled = [], [], 0

    def snapshot(self):
        return self.state, dict(self.info)

    def start(self, expected=None):
        self.started.append(expected)
        return True

    def confirm_install(self, minimized=False, precheck=None):
        if precheck is not None and not precheck():
            return False
        self.installed.append(minimized)
        return True

    def cancel(self):
        self.cancelled += 1


@pytest.fixture
def boxes(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: shown.append(self))
    return shown


@pytest.fixture
def on(monkeypatch):
    """설치판 + 공개키가 있는 것처럼 보이게 한다(공개 판은 공개키가 비어 있어 꺼져 있다)."""
    monkeypatch.setattr(uc, "in_app_update_available", lambda: True)
    monkeypatch.setattr(app_module, "in_app_update_available", lambda: True)
    monkeypatch.setattr(update_product, "install_kind", lambda: "installed")


@pytest.fixture
def app_ready(launch, monkeypatch):  # noqa: F811
    monkeypatch.setattr(SsakKimchiApp, "show_guide", lambda self: None)
    return launch()


def show_notice(app, signed=True):
    app._update._signed[LATEST] = (signed, time.time())
    app._on_update_result(dict(NEW_VERSION))


def click(monkeypatch, attr):
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: getattr(self, attr))


def test_build_without_a_key_only_opens_the_release_page(app_ready, boxes, monkeypatch):
    monkeypatch.setattr(pu, "PUBLIC_KEY", "")
    monkeypatch.setattr(update_product, "PUBLIC_KEY", "")
    app_ready._on_update_result(dict(NEW_VERSION))
    box, = boxes
    assert box.download_button is None and box.update_button is None
    assert box.open_button is not None and box.open_button.text() == "공식 릴리스 페이지 열기"
    assert app_ready._update._session is None  # 받기 도구를 만들지도 않는다


def test_installed_with_signed_list_shows_update_button_instead_of_the_download_link(app_ready, on, boxes):
    show_notice(app_ready)
    box, = boxes
    assert box.update_button is box.download_button and box.update_button.text() == "지금 업데이트"
    assert box.open_button is None
    assert box.snooze_button is not None and box.skip_button is not None  # 안 보기·건너뛰기는 그대로


def test_unsigned_or_unchecked_list_falls_back_to_the_download_link(app_ready, on, boxes):
    show_notice(app_ready, signed=False)
    box, = boxes
    assert box.update_button is None and box.open_button is not None


def test_signed_check_runs_first_and_the_notice_waits_for_it(app_ready, on, boxes, monkeypatch):
    probes = []
    monkeypatch.setattr(app_ready._update, "probe", lambda latest, then: probes.append((latest, then)))
    app_ready._on_update_result(dict(NEW_VERSION))
    assert [p[0] for p in probes] == [LATEST] and boxes == []
    app_ready._update._signed[LATEST] = (True, time.time())
    probes[0][1]()
    assert len(boxes) == 1 and boxes[0].update_button.text() == "지금 업데이트"


@pytest.mark.parametrize("busy,phrase", [
    ("recording", "녹화 중이라"),
    ("converting", "GIF로 바꾸는 중이라"),
    ("saving", "녹화를 저장하는 중이라"),
    ("scroll", "스크롤 캡처 중이라"),
])
def test_update_start_is_refused_with_the_reason_while_busy(app_ready, on, monkeypatch, busy, phrase):
    app = app_ready
    if busy == "recording":
        monkeypatch.setattr(app._recorder, "is_active", lambda: True)
    elif busy == "converting":
        monkeypatch.setattr(app._recorder, "is_converting", lambda: True)
    elif busy == "saving":
        monkeypatch.setattr(app._recorder, "is_saving", lambda: True)
    else:
        app._scroll_controller = SimpleNamespace()
    session = FakeSession()
    app._update._session = session
    app._update._signed[LATEST] = (True, time.time())
    app._begin_update(LATEST)
    assert session.started == []
    assert phrase in app._last_update_refusal and phrase in app.toasts[-1]


def test_update_starts_when_not_busy(app_ready, on):
    app = app_ready
    session = FakeSession()
    app._update._session = session
    app._update._signed[LATEST] = (True, time.time())
    app._begin_update(LATEST)
    assert session.started == [LATEST] and app._update_target == LATEST


def test_install_is_refused_while_busy(app_ready, on, monkeypatch):
    app = app_ready
    session = FakeSession("ready", {"version": LATEST})
    app._update._session = session
    monkeypatch.setattr(app._recorder, "is_active", lambda: True)
    assert "녹화 중" in app._update.confirm_install() and session.installed == []


def test_ready_update_waits_until_recording_ends(app_ready, on, boxes, monkeypatch):
    app = app_ready
    later = []
    monkeypatch.setattr(app_module.QTimer, "singleShot", lambda _ms, call: later.append(call))
    click(monkeypatch, "install_button")
    app._update._info = {"version": LATEST}
    session = FakeSession("ready", {"version": LATEST})
    app._update._session = session
    app._update._signed[LATEST] = (True, time.time())
    app._update_target = LATEST
    app._update_info = dict(NEW_VERSION)
    monkeypatch.setattr(app._recorder, "is_active", lambda: True)
    app._on_update_flow_state("ready", {"version": LATEST})
    assert boxes == [] and len(later) == 1 and session.installed == []
    monkeypatch.setattr(app._recorder, "is_active", lambda: False)
    later.pop()()
    assert len(boxes) == 1 and later == [] and session.installed == [False]
    assert app._update_installing is True


def test_flow_states_are_shown_and_failure_offers_the_release_page(app_ready, on, boxes):
    app = app_ready
    app._update_target = LATEST
    app._on_update_flow_state("checking", {})
    app._on_update_flow_state("downloading", {"done": 50, "total": 100})
    assert "내려받는 중" in app.toasts[-1]
    app._on_update_flow_state("installing", {})
    assert app._update_installing is True
    app._on_update_flow_state("failed", {"code": "offline", "message": pu.FRIENDLY["offline"]})
    assert app._update_installing is False
    box, = boxes
    assert pu.FRIENDLY["offline"] in box.informativeText()
    assert box.open_button is not None and box.open_button.text() == "공식 릴리스 페이지 열기"


def test_handoff_closes_the_app_without_the_recording_question(app_ready, on, monkeypatch):
    app = app_ready
    closed = []
    monkeypatch.setattr(app, "quit", lambda: closed.append(True))
    app._on_update_flow_state("handed_off", {})
    assert app._update_installing is True and closed == [True]


def test_settings_that_cannot_be_saved_stop_the_install_and_keep_the_app(app_ready, on, monkeypatch):
    app = app_ready
    session = FakeSession("ready", {"version": LATEST})
    app._update._session = session
    monkeypatch.setattr(app, "_save_data", lambda: False)
    assert app._save_for_update() is False
    assert app._update.confirm_install() != "" and session.installed == []


def _installed_exe(monkeypatch, tmp_path):
    exe = tmp_path / update_product.EXE_NAME
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(uc.sys, "frozen", True, raising=False)
    monkeypatch.setattr(uc.sys, "executable", str(exe))
    return exe


def test_outcome_done_only_when_the_completion_marker_matches_this_version(app_ready, on, monkeypatch, tmp_path):
    exe = _installed_exe(monkeypatch, tmp_path)
    app = app_ready
    root = app._update.cache_dir
    root.mkdir(parents=True)
    pu.atomic_json(root / "state.json", {"highest": VERSION, "installing": VERSION})
    (exe.parent / update_product.INSTALL_MARKER).write_text(VERSION, encoding="ascii")
    app._announce_update_outcome()
    assert "업데이트했어요" in app.toasts[-1]
    assert "installing" not in json.loads((root / "state.json").read_text(encoding="utf-8"))


def test_outcome_unfinished_keeps_the_setup_and_offers_reinstall(app_ready, on, boxes, monkeypatch, tmp_path):
    _installed_exe(monkeypatch, tmp_path)
    app = app_ready
    root = app._update.cache_dir
    root.mkdir(parents=True)
    pu.atomic_json(root / "state.json", {"highest": LATEST, "installing": LATEST})
    app._announce_update_outcome()  # 완료 표시가 없다
    assert app._update.unfinished == LATEST
    box, = boxes
    assert box.resume_button.text() == "다시 설치하기"
    assert box.open_button is not None
    click(monkeypatch, "resume_button")
    resumed, closed = [], []
    monkeypatch.setattr(app._update, "resume", lambda: resumed.append(True) or "")
    monkeypatch.setattr(app, "quit", lambda: closed.append(True))
    app._show_update_resume(LATEST)
    assert resumed == [True] and closed == [True] and app._update_installing is True
    assert json.loads((root / "state.json").read_text(encoding="utf-8"))["installing"] == LATEST


@pytest.mark.parametrize("kind", ["portable", "dev"])
def test_portable_and_dev_runs_never_read_or_clear_the_update_record(app_ready, on, monkeypatch, kind):
    monkeypatch.setattr(update_product, "install_kind", lambda: kind)
    app = app_ready
    root = app._update.cache_dir
    root.mkdir(parents=True)
    pu.atomic_json(root / "state.json", {"highest": LATEST, "installing": LATEST})
    before = (root / "state.json").read_bytes()
    app._announce_update_outcome()
    assert (root / "state.json").read_bytes() == before


def test_resume_refuses_while_recording_and_when_the_setup_is_gone(app_ready, on, monkeypatch):
    app = app_ready
    app._update.unfinished = LATEST
    monkeypatch.setattr(app._recorder, "is_active", lambda: True)
    assert "녹화 중" in app._update.resume()
    monkeypatch.setattr(app._recorder, "is_active", lambda: False)
    assert "받아 둔 설치 파일을 찾지 못했어요" in app._update.resume()


def _macro_head(rel):
    done = subprocess.run(["git", "-C", str(MACRO), "show", f"HEAD:{rel}"], capture_output=True)
    return done.stdout if done.returncode == 0 else (MACRO / rel).read_bytes()


def test_shared_update_files_are_byte_identical_to_the_macro_when_present():
    if not MACRO.is_dir():
        pytest.skip("본보기 저장소가 없는 환경")
    for rel in ("publisher_update.py", "update_controller.py", "installer_common.iss", "tools/publisher_sign.py"):
        assert (ROOT / rel).read_bytes() == _macro_head(rel), rel


def test_app_specific_values_live_only_in_update_product():
    shared = (ROOT / "publisher_update.py").read_text(encoding="utf-8")
    product = (ROOT / "update_product.py").read_text(encoding="utf-8")
    for literal in (pu.PRODUCT, pu.REPOSITORY.split("/")[1], "gyqls051-arch", "싹싹"):
        assert literal not in shared, literal
    assert pu.PRODUCT in product and "REPOSITORY" in product and len(product.splitlines()) < 80
    assert pu.PRODUCT == "SsakSsakCapture"
    assert pu.REPOSITORY == "gyqls051-arch/ssakssak-capture"
    assert pu.ASSET_NAME == "Setup_SsakKimchiCapture.exe"
    assert update_product.EXE_NAME == "싹싹김치 캡처.exe"
    assert re.fullmatch(r"[0-9a-f]{64}", update_product.PUBLIC_KEY)
    assert pu.PUBLIC_KEY == update_product.PUBLIC_KEY


def test_signature_check_module_is_not_loaded_when_the_app_starts():
    """cryptography 는 업데이트를 확인할 때만 불러온다(앱을 켜는 시간에 넣지 않는다)."""
    code = ("import sys; import ssakkimchi.app, update_controller, publisher_update; "
            "assert 'cryptography' not in sys.modules, 'cryptography was imported at startup'")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, env=env)
    assert done.returncode == 0, done.stderr[-400:]


def test_installer_relaunches_after_the_marker_and_keeps_the_app_rules():
    root_iss = (ROOT / "installer.iss").read_text(encoding="utf-8-sig")
    app_iss = (ROOT / "tools" / "installer.iss").read_text(encoding="utf-8-sig")
    common = (ROOT / "installer_common.iss").read_text(encoding="utf-8-sig")
    assert '#include "tools\\installer.iss"' in root_iss
    assert '#include "installer_common.iss"' in root_iss
    assert '#define MyAppId "{{B7A4F5E2-9C2D-4B1A-8E3F-1F2A3B4C5D6E}"' in app_iss
    assert '#define MyOutputBaseFilename "Setup_SsakKimchiCapture_" + MyAppVersion' in app_iss
    assert "function IsOurShortcutPath(" in app_iss and "function IsOurShortcut(" in app_iss
    assert "function IsOurShortcutOrMissing(" in app_iss
    assert "Qt6VirtualKeyboard.dll" in app_iss and "IsOurShortcutOrMissing" in app_iss
    step = common.split("procedure CurStepChanged", 1)[1]
    assert step.index("SaveStringToFile(ExpandConstant('{app}\\install-complete.txt')") < step.index("RelaunchApp();")
    assert "ssInstall" in step and "DeleteFile(ExpandConstant('{app}\\install-complete.txt'))" in step
    assert "SweepStale" not in common and "DelTree" not in common and "DeleteUserData" not in common
    assert "GetSHA256OfFile(" in common and "'# ssak-owned-v1'" in common
    assert "SSAK_PACKAGE_LIST_NAME" in common and "SaveStringsToUTF8File" in common and "ScanOwnedFiles" not in common
    assert "CurUninstallStepChanged" in common and "usUninstall" in common
    assert "kept changed file" in common and "PathChainHasReparse" in common and "TreeHasReparse" in common
    assert "PrepareTransitionBackup" in common
    files = app_iss.split("[Files]", 1)[1].split("[", 1)[0]
    source_lines = [line for line in files.splitlines() if line.strip().startswith("Source:")]
    assert source_lines and all("uninsneveruninstall" in line for line in source_lines)
    assert "install-complete.txt" == update_product.INSTALL_MARKER
    assert '#error dist\\{#MyDistDir}\\keep-list.txt' in common
    assert 'MyAppMutex "Local\\SSAKKIMCHI_CAPTURE_SINGLE_INSTANCE_v1"' in app_iss


def test_package_builds_the_onedir_bundle_with_a_keep_list_and_signature_parts():
    spec = (ROOT / "build.spec").read_text(encoding="utf-8")
    package = (ROOT / "tools" / "package.py").read_text(encoding="utf-8")
    assert "exclude_binaries=True" in spec and "COLLECT(" in spec
    assert 'ISS_PATH = ROOT / "installer.iss"' in package
    assert "make_keep_list(APP_FOLDER)" in package
    assert "cryptography/hazmat/bindings/_rust" in package and "_cffi_backend" in package


def test_requirements_and_license_notice_include_the_signature_check_parts():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    for package in ("cryptography==51.0.1", "cffi==2.1.1", "pycparser==3.12"):
        assert re.search(rf"^{re.escape(package)}\s+--hash=sha256:[0-9a-f]{{64}}", req, re.M), package
    licenses = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    assert "cryptography 51.0.1" in licenses and "CRYPTOGRAPHY-APACHE-2.0.txt" in licenses
    for name in ("CFFI-LICENSE.txt", "CRYPTOGRAPHY-APACHE-2.0.txt", "CRYPTOGRAPHY-BSD-3.txt",
                 "PYCPARSER-BSD-3.txt"):
        assert (ROOT / "licenses" / name).stat().st_size > 500, name
