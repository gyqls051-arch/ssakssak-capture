from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QMessageBox

from ssakkimchi import app as app_module
from ssakkimchi import ssak_installer, update_check, update_dialog
from ssakkimchi.app import SsakKimchiApp

URL = "https://github.com/gyqls051-arch/ssakssak-capture/releases/latest"
CONFIG = ssak_installer.Config("ssakssak-capture", "Setup_SsakKimchiCapture_{version}.exe", "inno",
                               "SsakSsak Capture", "싹싹김치 캡처.exe")


class FakeClient:
    def __init__(self):
        self.calls = []

    def begin(self, version, **kwargs):
        self.calls.append(("begin", version, kwargs))
        return True

    def install(self):
        self.calls.append(("install",))
        return True

    def cancel(self):
        self.calls.append(("cancel",))


@pytest.fixture
def app(monkeypatch):
    item = SsakKimchiApp.__new__(SsakKimchiApp)  # 단축키·레지스트리·트레이를 건드리지 않는다.
    item._update_client = FakeClient()
    item._update_installing = False
    item._update_info = {}
    item.busy = False
    monkeypatch.setattr(SsakKimchiApp, "_update_busy", lambda self: self.busy)
    return item


@pytest.fixture
def shown(monkeypatch):
    boxes = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: boxes.append(self))
    return boxes


@pytest.mark.parametrize("kind", ["new_version", "force_update"])
def test_metadata_is_passed_to_begin(app, kind):
    app._on_update_result({"kind": kind, "latest": "1.0.6", "release_tag": "v1.0.6", "sha256": "a" * 64})
    app._on_update_result({"kind": kind, "latest": "1.0.6", "release_tag": "v1.0.6", "sha256": ""})
    assert app._update_client.calls == [
        ("begin", "1.0.6", {"release_tag": "v1.0.6", "sha256": "a" * 64}),
        ("begin", "1.0.6", {"release_tag": "v1.0.6", "sha256": None})]


@pytest.mark.parametrize("reason", list(ssak_installer._MESSAGES))
@pytest.mark.parametrize("kind", ["manual_update", "install_error"])
def test_every_reason_shows_cause_and_official_page(app, shown, monkeypatch, kind, reason):
    opened = []
    monkeypatch.setattr(update_dialog.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    app._update_installing = True
    info = ssak_installer.manual_update_info("ssakssak-capture", reason)
    app._on_update_result({"kind": kind, "latest": "1.0.6", **info})
    box, = shown
    assert info["message"] in box.informativeText()
    assert "계속 사용할 수 있습니다" not in box.informativeText()
    assert box.open_button.text() == "공식 릴리스 페이지 열기"
    assert opened == [] and app._update_client.calls == []
    box.open_button.click()
    assert opened == [URL]
    assert app._update_installing is (kind == "manual_update")


@pytest.mark.parametrize("url", ["", None, "https://example.com/releases/latest",
                                 "https://github.com/other/ssakssak-capture/releases/latest"])
def test_untrusted_link_is_hidden(url):
    box = update_dialog.build_notice({"kind": "install_error", "message": "m", "manual_url": url})
    assert box.open_button is None
    assert len(box.buttons()) == 1


def test_required_update_and_notes_are_shown():
    box = update_dialog.build_notice({"kind": "manual_update", "latest": "1.0.6", "required": True,
                                      "message": "m", "release_notes": "녹화 수정", "manual_url": URL})
    assert "1.0.6" in box.text() and "지원이 종료" in box.text()
    assert "녹화 수정" in box.informativeText()


def test_killswitch_is_shown_and_network_error_is_quiet(app, shown):
    app._on_update_result({"kind": "error", "reason": "network_error", "message": "x", "manual_url": URL})
    app._on_update_result({"kind": "uptodate"})
    assert shown == []
    app._on_update_result({"kind": "killswitch", "message": "중지", "manual_url": URL})
    assert shown[0].informativeText() == "중지"


def test_notice_waits_until_recording_ends(app, shown, monkeypatch):
    later = []
    monkeypatch.setattr(app_module.QTimer, "singleShot", lambda _ms, call: later.append(call))
    app.busy = True
    app._on_update_result({"kind": "manual_update", "message": "m", "manual_url": URL})
    assert shown == [] and len(later) == 1
    app.busy = False
    later.pop()()
    assert len(shown) == 1


def test_ready_update_waits_until_recording_ends(app, shown, monkeypatch):
    later = []
    monkeypatch.setattr(app_module.QTimer, "singleShot", lambda _ms, call: later.append(call))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: pytest.fail("modal during recording"))
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self.install_button)
    app.busy = True
    app._on_update_result({"kind": "install_ready"})
    later.pop()()
    assert shown == [] and len(later) == 1 and app._update_client.calls == []
    app.busy = False
    later.pop()()
    assert len(shown) == 1 and later == []
    assert app._update_client.calls == [("install",)]


def test_quit_discards_waiting_update_without_modal(app, shown, monkeypatch):
    later = []
    monkeypatch.setattr(app_module.QTimer, "singleShot", lambda _ms, call: later.append(call))
    monkeypatch.setattr(app_module.QApplication, "quit", lambda: None)
    for name in ("_restore_prtsc_on_exit", "_detach_ocr_worker", "_show_exit_ad"):
        monkeypatch.setattr(SsakKimchiApp, name, lambda self: None)
    app._hotkeys = SimpleNamespace(stop=lambda: None)
    app._tray = SimpleNamespace(hide=lambda: None)
    app.busy = True
    app._on_update_result({"kind": "install_ready"})
    app.quit()
    app.busy = False
    later.pop()()
    assert shown == [] and app._update_client.calls == [("cancel",)]


@pytest.mark.parametrize("accept,expected", [(True, ("install",)), (False, ("cancel",))])
def test_install_needs_explicit_choice(app, monkeypatch, accept, expected):
    monkeypatch.setattr(QMessageBox, "exec", lambda self: None)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self.install_button if accept else None)
    app._on_update_result({"kind": "install_ready"})
    assert app._update_client.calls == [expected]
    assert app._update_installing is accept


def test_unsigned_app_gets_manual_update_without_download(monkeypatch, tmp_path):
    target = tmp_path / "싹싹김치 캡처.exe"
    target.write_bytes(b"MZ")
    monkeypatch.setattr(ssak_installer.sys, "frozen", True, raising=False)
    monkeypatch.setattr(ssak_installer.sys, "executable", str(target))
    monkeypatch.setattr(ssak_installer, "inspect_signature", lambda _p: {"status": "NotSigned"})
    monkeypatch.setattr(ssak_installer, "open_remote", lambda _u: pytest.fail("downloaded"))
    monkeypatch.setattr(update_check, "fetch_version_json", lambda *a, **k: {"latest_version": "1.0.6"})
    results = []
    client = ssak_installer.Client(CONFIG, "1.0.5", results.append)
    update_check.check_for_update("1.0.5", SsakKimchiApp.VERSION_INFO_URL, results.append, client=client).join(10)
    result, = results
    assert (result["kind"], result["reason"], result["manual_url"]) == ("manual_update", "unsigned_current", URL)
