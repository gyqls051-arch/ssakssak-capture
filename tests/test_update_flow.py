from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QMessageBox

from ssakkimchi import app as app_module
from ssakkimchi import update_check, update_dialog
from ssakkimchi.app import SsakKimchiApp

URL = "https://github.com/gyqls051-arch/ssakssak-capture/releases/latest"


class FakeController:
    def __init__(self):
        self.calls = []
        self.probes = []
        self._signed = {}
        self._session = None

    def signed_result(self, latest):
        return self._signed.get(latest)

    def usable_for(self, latest):
        return self._signed.get(latest) is True

    def probe(self, latest, then):
        self.probes.append((latest, then))

    def start(self, latest):
        self.calls.append(("start", latest))
        return ""

    def cancel(self):
        self.calls.append(("cancel",))

    def confirm_install(self, minimized=False):
        self.calls.append(("confirm_install", minimized))
        return ""


@pytest.fixture
def app(monkeypatch):
    item = SsakKimchiApp.__new__(SsakKimchiApp)  # 단축키·레지스트리·트레이를 건드리지 않는다.
    item._dock = SimpleNamespace(open_captures_dir=lambda: None, hide_all=lambda: None)
    item._update = FakeController()
    item._update_installing = False
    item._update_info = {}
    item._last_update_info = {}
    item._settings_dialog = None
    item._guide_dialog = None
    item._quitting = False
    item._shared_region_overlay = SimpleNamespace(dismiss=lambda: None)
    item.busy = False
    monkeypatch.setattr(SsakKimchiApp, "_update_busy", lambda self: self.busy)
    monkeypatch.setattr(app_module, "in_app_update_available", lambda: False)
    return item


@pytest.fixture
def shown(monkeypatch):
    boxes = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: boxes.append(self))
    return boxes


@pytest.fixture(autouse=True)
def prefs_path(monkeypatch, tmp_path):
    path = tmp_path / "update_prefs.json"
    monkeypatch.setattr(app_module, "update_prefs_path", lambda: path)
    monkeypatch.setattr(app_module.Toast, "show_text", lambda *a, **k: None)
    return path


@pytest.mark.parametrize("kind", ["new_version", "force_update"])
def test_nothing_is_downloaded_without_a_click(app, shown, kind):
    app._on_update_result({"kind": kind, "latest": "1.0.8", "release_notes": "녹화 수정"})
    box, = shown
    assert app._update.calls == []
    assert box.download_button is None and box.open_button is not None
    assert f"{app_module.VERSION} → 새 버전 1.0.8" in box.informativeText()
    assert "녹화 수정" in box.informativeText()


def test_manual_update_shows_cause_and_official_page(app, shown, monkeypatch):
    opened = []
    monkeypatch.setattr(update_dialog.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    app._on_update_result({"kind": "manual_update", "latest": "1.0.6", "message": "직접 받아 주세요", "manual_url": URL})
    box, = shown
    assert "직접 받아 주세요" in box.informativeText()
    assert box.open_button.text() == "공식 릴리스 페이지 열기"
    assert opened == [] and app._update.calls == []
    box.open_button.click()
    assert opened == [URL]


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
    assert box.snooze_button is None and box.skip_button is None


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


def test_quit_discards_waiting_update_without_modal(app, shown, monkeypatch):
    monkeypatch.setattr(SsakKimchiApp, "_recording_lets_quit", lambda self: True)
    monkeypatch.setattr(app_module.QApplication, "quit", lambda: None)
    for name in ("_restore_prtsc_on_exit", "_detach_ocr_worker", "_show_exit_ad"):
        monkeypatch.setattr(SsakKimchiApp, name, lambda self: None)
    app._hotkeys = SimpleNamespace(stop=lambda: None)
    app._recorder = SimpleNamespace(cancel=lambda: None)
    app._tray = SimpleNamespace(hide=lambda: None)
    app._record_pill = SimpleNamespace(hide_pill=lambda: None)
    app._scroll_controller = None
    app.quit()
    assert shown == [] and app._update.calls == [("cancel",)]


NEW = {"kind": "new_version", "latest": "1.0.8", "release_tag": "v1.0.8"}


def click(monkeypatch, name):
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: getattr(self, name))


def test_snooze_hides_for_seven_days_but_not_killswitch_or_manual(app, shown, monkeypatch, prefs_path):
    now = [1_800_000_000.0]
    monkeypatch.setattr(update_check.time, "time", lambda: now[0])
    click(monkeypatch, "snooze_button")
    app._on_update_result(NEW)
    app._on_update_result({**NEW, "latest": "1.0.9"})
    assert len(shown) == 1
    app._on_update_result({**NEW, "manual": True})
    assert len(shown) == 2
    app._on_update_result({"kind": "killswitch", "message": "중지"})
    app._on_update_result({"kind": "manual_update", "required": True, "latest": "1.0.8", "message": "m"})
    assert len(shown) == 4 and shown[3].snooze_button is None and shown[3].skip_button is None
    now[0] += 7 * 86400 + 1
    app._on_update_result(NEW)
    assert len(shown) == 5


def test_skip_hides_only_that_version(app, shown, monkeypatch, prefs_path):
    click(monkeypatch, "skip_button")
    app._on_update_result(NEW)
    app._on_update_result(NEW)
    assert len(shown) == 1
    app._on_update_result({**NEW, "latest": "1.0.9"})
    assert len(shown) == 2
    assert update_check.load_alert_prefs(prefs_path).skipped_version == "1.0.9"


@pytest.fixture
def network(monkeypatch, app, prefs_path):
    """version.json 요청을 세고, 워커가 끝날 때까지 기다려 결과를 모은다."""
    state = SimpleNamespace(data={"latest_version": "99.0.0"}, requests=0, results=[])

    def fetch(*_a, **_k):
        state.requests += 1
        return state.data

    real = update_check.check_for_update

    def check(*args, **kwargs):
        thread = real(*args, **kwargs)
        if thread is not None:
            thread.join(10)
        return thread

    monkeypatch.setattr(update_check, "fetch_version_json", fetch)
    monkeypatch.setattr(app_module, "check_for_update", check)
    app._update_bridge = SimpleNamespace(received=SimpleNamespace(emit=state.results.append))
    return state


def test_start_check_is_on_by_default(app, network):
    app._check_updates_at_start()
    assert network.requests == 1 and network.results[0]["kind"] == "new_version"


@pytest.mark.parametrize("data,kinds", [
    ({"latest_version": "99.0.0"}, []),
    ({"latest_version": "99.0.0", "min_supported_version": "98.0.0"}, []),
    ({"latest_version": "99.0.0", "killswitch": True}, ["killswitch"]),
])
def test_switched_off_reads_once_for_killswitch_only(app, network, prefs_path, data, kinds):
    update_check.set_auto_check_enabled(prefs_path, False)
    network.data = data
    app._check_updates_at_start()
    assert network.requests == 1
    assert [r["kind"] for r in network.results] == kinds


def test_manual_check_works_while_switched_off(app, network, prefs_path):
    update_check.set_auto_check_enabled(prefs_path, False)
    app.check_updates_now()
    result, = network.results
    assert result["kind"] == "new_version" and result["manual"] is True


def test_settings_dialog_saves_toggle_and_resets_alerts(app, network, prefs_path, monkeypatch):
    update_check.skip_update_version(prefs_path, "1.0.8")
    network.data = {"latest_version": "1.0.0"}
    seen = []

    def use_dialog(dialog):
        assert dialog.auto_check.isChecked()
        assert "1.0.8" in dialog.paused.text()
        dialog.reset_button.click()
        assert dialog.paused.text() == ""
        dialog.auto_check.click()
        dialog.check_button.click()
        assert not dialog.check_button.isEnabled()
        app._on_update_result(network.results.pop())
        assert dialog.check_button.isEnabled() and "최신 버전" in dialog.status.text()
        app._on_update_result({"kind": "error", "message": "연결 안 됨", "manual": True})
        assert dialog.status.text() == "연결 안 됨"
        seen.append(dialog)

    monkeypatch.setattr(app_module.SettingsDialog, "exec", use_dialog)
    app.open_settings()
    assert len(seen) == 1 and app._settings_dialog is None
    prefs = update_check.load_alert_prefs(prefs_path)
    assert (prefs.auto_check_enabled, prefs.skipped_version, prefs.snooze_until) == (False, None, None)
