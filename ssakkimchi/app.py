import atexit
import os
import warnings
from pathlib import Path
from typing import List

from PySide6.QtCore import QRect, QTimer, Qt
from PySide6.QtGui import QCursor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from . import ui
from .capture_core import active_screen_info
from .capture_exclude import exclude_from_capture
from .capture_preview import CapturePreview
from .capture_storage import save_image
from .color_picker import ColorPickerOverlay
from .distance_overlay import DistanceOverlay
from .dock import Dock
from .full_capture import capture_screen_image
from .actions import action_labels, default_hotkeys
from .hotkeys import HotkeyManager
from .hotkey_dialog import HotkeyDialog
from .paths import update_prefs_path, user_root
from .safe_json import write_text
from .settings import get_captures_dir, saved_elsewhere
from .settings_dialog import SettingsDialog
from .palette_panel import PalettePanel
from .recording import RecordRegion, RecordingController
from .recording_pill import RecordingPill
from .logging_setup import collect_diagnostics, get_logger, logs_dir
from .threads import release
from .system_integration import (
    disable_snipping_route,
    enable_snipping_route,
    get_prtsc_routes_to_snipping,
    read_snipping_route_raw,
    restore_snipping_route,
)
from .version import VERSION, version_string
from .update_check import (
    check_for_update,
    clear_alert_suppression,
    load_alert_prefs,
    set_auto_check_enabled,
    should_auto_check,
    should_show_update_alert,
    skip_update_version,
    snooze_update_alerts,
)
from .update_bridge import UpdateBridge
from .update_dialog import build_install_confirm, build_notice, build_resume_notice
import update_product
from update_controller import UpdateController, in_app_update_available


log = get_logger("app")
from . import region_capture as region_capture_module
from .region_capture import RegionCaptureOverlay
from .shell_utils import reveal_in_explorer
from .storage import load_data, prtsc_record, save_data
from .toast import Toast
from .tokens import APP_NAME, PALETTE_MAX_HISTORY, PANEL_GAP, PANEL_HEIGHT
from .tray import TrayController
from .window_capture import WindowCaptureSession


def ocr_available() -> bool:
    """Windows OCR을 쓸 수 있는지. winsdk 는 OCR을 처음 쓸 때만 읽는다(시작 시간)."""
    try:
        from .ocr_engine import is_available
    except Exception:
        return False
    return is_available()


class SsakKimchiApp:
    def __init__(self) -> None:
        self._data = load_data()
        self._update_bridge = UpdateBridge(self._on_update_result)
        self._update_installing = False
        self._update_info: dict = {}
        self._last_update_info: dict = {}
        self._capture_pending = False
        # 앱 안 업데이트: 설치판 + 공개키가 있을 때만 켜진다(update_controller.py). 아니면 지금처럼 공식 릴리스 페이지만 연다.
        self._update = UpdateController(
            VERSION, user_root() / "updates" / "publisher",
            self._update_bridge.called.emit,
            busy_reason=self._update_busy_reason,
        )
        self._update.listener = self._on_update_flow_state
        self._update.precheck = self._save_for_update
        self._update_target = ""
        self._downloading_toast_shown = False

        # PrtSc 레지스트리 안전망: 앱 시작 시점의 '원래 값'을 보존해 두고,
        # 종료 시(정상 quit + 비정상 종료 모두) 이 값으로 복원한다.
        # disable_snipping_route()로 0을 써둔 채 크래시/강제종료되면
        # PrintScreenKeyForSnippingEnabled=0 이 영구히 남아 OS의 PrtSc가
        # 먹통이 되는데, 이를 막기 위한 장치.
        # 원래 값은 끄기 전에 파일에도 적어 둔다. 복원하지 못하고 꺼졌다면
        # 지금 레지스트리 값은 우리가 쓴 0이므로, 적어 둔 값을 원래 값으로 쓴다.
        # 적어 둔 값을 믿을 수 없으면 되돌리지 않는다 (_sync_prtsc_route에서 알린다).
        pending = self._data["settings"].get("prtsc_original")
        known = pending is not None and "value" in pending
        self._prtsc_original = pending["value"] if known else None
        self._prtsc_taken_over = known
        self._prtsc_restored = False
        # 인터프리터 강제 종료/예외 경로에서도 한 번은 복원이 돌도록 atexit 등록.
        atexit.register(self._restore_prtsc_on_exit)

        self._dock = Dock()
        self._dock.restore_state(self._data["settings"].get("dock", {}))
        self._panel = PalettePanel()
        self._shared_region_overlay = RegionCaptureOverlay()
        self._color_overlay = ColorPickerOverlay()
        self._window_session = WindowCaptureSession()
        self._distance_overlay = DistanceOverlay()
        self._scroll_controller = None
        self._ocr_worker = None
        self._recorder = RecordingController()
        self._record_pill = RecordingPill()
        self._record_mode: str | None = None
        self._overlay_signals_bound = False
        self._preview = CapturePreview()
        self._hotkeys = HotkeyManager()

        self._tray = TrayController(
            on_toggle_dock=self.toggle_dock,
            on_region=self.start_region_capture,
            on_color=self.start_color_pick,
            on_quit=self.quit,
            on_record=self._toggle_record_video,
            on_gif=self._toggle_record_gif,
            on_update_settings=self.open_settings,
            on_full=self.start_full_capture,
            on_window=self.start_window_capture,
        )

        self._panel.set_palette(self._data.get("palette", []))
        self._color_active = False
        self._panel_visible = False

        self._dock.item_clicked.connect(self._on_dock_clicked)
        self._dock.tucked.connect(self._on_dock_tucked)
        self._dock.quit_requested.connect(self.quit)
        self._dock.hide_requested.connect(self._hide_dock)
        self._dock.hotkey_settings_requested.connect(self.open_hotkey_dialog)
        self._dock.prtsc_takeover_requested.connect(self.take_over_prtsc_key)
        self._dock.prtsc_release_requested.connect(self.release_prtsc_key)
        self._dock.about_requested.connect(self.show_about_dialog)
        self._dock.update_settings_requested.connect(self.open_settings)
        self._dock.state_changed.connect(self._save_dock_state)

        self._panel.swatch_clicked.connect(self._on_palette_swatch_clicked)
        self._panel.swatch_removed.connect(self._on_palette_swatch_removed)
        self._panel.export_requested.connect(self._on_export)
        self._panel.collapse_requested.connect(self._collapse_panel)

        self._color_overlay.picked.connect(self._on_color_picked)
        self._color_overlay.cancelled.connect(self._on_color_cancelled)

        self._window_session.captured.connect(self._on_window_captured)
        self._window_session.cancelled.connect(self._on_capture_overlay_cancelled)

        self._distance_overlay.measured.connect(self._on_distance_measured)
        self._distance_overlay.cancelled.connect(self._on_capture_overlay_cancelled)

        self._record_region_rect: QRect | None = None
        self._recorder.started.connect(self._on_recording_started)
        self._recorder.progress.connect(self._record_pill.update_elapsed)
        self._recorder.finished.connect(self._on_recording_finished)
        self._recorder.failed.connect(self._on_recording_failed)
        self._recorder.rescuing.connect(self._record_pill.show_saving)
        self._recorder.recovered.connect(self._on_recordings_recovered)
        self._record_pill.stop_clicked.connect(self._stop_recording)

        self._hotkeys.triggered.connect(self._on_hotkey, type=Qt.QueuedConnection)

    def start(self) -> None:
        self._recorder.recover_leftovers()
        self._dock.show_anchored()
        self._sync_prtsc_route()
        bindings = self._current_hotkey_bindings()
        ok = self._apply_hotkeys(bindings)
        if self._hotkeys.rejected:
            Toast.show_text(self._rejected_hotkeys_text(), duration_ms=4000)
        elif not ok and any((v or "").strip() for v in bindings.values()):
            Toast.show_text(
                "전역 단축키 등록 실패 — 도크/트레이로 이용해 주세요", duration_ms=3200
            )
        if not self._data["settings"].get("guide_seen"):
            self.show_guide()
        # 안내의 '다시 설치하기'가 앱을 끝내려면 이벤트 루프가 돌고 있어야 한다. start() 안에서 바로 띄우면 그때 부른 종료를 Qt 가 무시한다.
        QTimer.singleShot(0, self._announce_update_outcome)
        # 백그라운드 업데이트 체크 — 결과 dict를 GUI 스레드로 marshal.
        self._check_updates_at_start()

    # 리포 루트의 version.json (raw.githubusercontent — 무료, CI가 태그 릴리스 때 갱신)
    VERSION_INFO_URL = (
        "https://raw.githubusercontent.com/gyqls051-arch/ssakssak-capture/main/version.json"
    )

    _quitting = False

    _quit_after_recording = False
    _quit_prompt_open = False
    _settings_dialog = None
    _guide_dialog = None
    _hotkey_dialog_open = False

    def _save_data(self) -> bool:
        """설정 저장. 실패해도 앱은 계속 쓰고, 다음 실행에 남지 않는다고 알린다."""
        try:
            save_data(self._data)
            return True
        except OSError:
            log.exception("saving settings failed")
            Toast.show_text("설정을 저장하지 못했습니다 · 다음 실행 때 사라질 수 있어요",
                            duration_ms=3200)
            return False

    def _save_dock_state(self) -> None:
        self._data.setdefault("settings", {})["dock"] = self._dock.state()
        self._save_data()

    def _rejected_hotkeys_text(self) -> str:
        labels = dict(action_labels())
        names = ", ".join(labels.get(a, a) for a in self._hotkeys.rejected)
        if getattr(self._hotkeys, "duplicates", None):
            return (f"같은 단축키를 여러 동작에 지정해 등록하지 못했습니다: {names}\n"
                    "단축키 설정에서 겹치지 않게 바꿔 주세요")
        return f"등록하지 못한 단축키: {names}\n단축키 설정에서 다른 키로 바꿔 주세요"

    def show_guide(self, parent=None) -> None:
        """처음 사용 안내를 연다. 처음 켤 때 한 번만 저절로 뜬다.
        설정에서 열면 설정 창을 부모로 둬서 설정이 모달이어도 조작할 수 있게 한다."""
        if self._guide_dialog is not None:
            if parent is not None and self._guide_dialog.parent() is not parent:
                flags = self._guide_dialog.windowFlags()
                self._guide_dialog.setParent(parent)
                self._guide_dialog.setWindowFlags(flags)
                self._guide_dialog.show()
            self._guide_dialog.raise_()
            self._guide_dialog.activateWindow()
            return
        from .guide import GuideDialog
        dlg = GuideDialog(self._captures_folder(), parent=parent)
        dlg.folder_requested.connect(self._dock.open_captures_dir)
        dlg.finished.connect(self._on_guide_closed)
        self._guide_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_guide_closed(self, _result: int = 0) -> None:
        self._guide_dialog = None
        settings = self._data.setdefault("settings", {})
        if settings.get("guide_seen") is not True:
            settings["guide_seen"] = True
            self._save_data()

    def _check_updates_at_start(self) -> None:
        """자동 확인. 꺼 두었으면 같은 파일을 한 번만 읽어 사용 중지 안내에만 쓴다."""
        prefs = load_alert_prefs(update_prefs_path())
        emit = self._update_bridge.received.emit
        if should_auto_check(prefs):
            check_for_update(VERSION, self.VERSION_INFO_URL, emit, prefs=prefs)
            return

        def only_killswitch(result: dict) -> None:
            if result.get("kind") == "killswitch":
                emit(result)

        check_for_update(VERSION, self.VERSION_INFO_URL, only_killswitch)

    def check_updates_now(self) -> None:
        """수동 확인. 자동 확인 설정이나 미뤄 둔 알림과 관계없이 결과를 보여 준다."""
        if self._settings_dialog is not None:
            self._settings_dialog.set_checking(True)
        emit = self._update_bridge.received.emit
        check_for_update(
            VERSION, self.VERSION_INFO_URL, lambda d: emit({**d, "manual": True}), manual=True,
        )

    def open_settings(self) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dlg = SettingsDialog(VERSION, load_alert_prefs(update_prefs_path()),
                             self._captures_folder(), get_prtsc_routes_to_snipping())

        def change_folder() -> None:
            self._dock.change_captures_dir(dlg)
            dlg.show_folder(self._captures_folder())

        def change_prtsc(change) -> None:
            change()
            dlg.show_prtsc(get_prtsc_routes_to_snipping())

        dlg.folder_change_requested.connect(change_folder)
        dlg.folder_open_requested.connect(self._dock.open_captures_dir)
        dlg.hotkeys_requested.connect(self.open_hotkey_dialog)
        dlg.prtsc_takeover_requested.connect(lambda: change_prtsc(self.take_over_prtsc_key))
        dlg.prtsc_release_requested.connect(lambda: change_prtsc(self.release_prtsc_key))
        dlg.about_requested.connect(self.show_about_dialog)
        dlg.guide_requested.connect(lambda: self.show_guide(dlg))
        dlg.auto_check_changed.connect(
            lambda on: self._change_update_prefs(set_auto_check_enabled, on))
        dlg.alerts_reset_requested.connect(
            lambda: self._change_update_prefs(clear_alert_suppression))
        dlg.check_requested.connect(self.check_updates_now)
        self._settings_dialog = dlg
        if self._guide_dialog is not None:
            self.show_guide(dlg)  # 먼저 열려 있던 안내도 모달 설정 위에서 조작할 수 있게
        try:
            dlg.exec()
        finally:
            self._settings_dialog = None
            if self._guide_dialog is not None and self._guide_dialog.parent() is dlg:
                self._guide_dialog.close()

    @staticmethod
    def _captures_folder() -> Path | None:
        try:
            return get_captures_dir()
        except OSError:
            return None

    def _change_update_prefs(self, change, *args) -> None:
        path = update_prefs_path()
        try:
            change(path, *args)
        except OSError:
            log.exception("saving update prefs failed")
            Toast.show_text("업데이트 설정을 저장하지 못했습니다", duration_ms=3000)
        if self._settings_dialog is not None:
            self._settings_dialog.show_prefs(load_alert_prefs(path))

    def _update_busy(self) -> bool:
        return (self._recorder.is_active() or self._scroll_controller is not None
                or self._ocr_worker is not None or self._capture_pending
                or self._color_active or self._preview.isVisible()
                or getattr(self, "_guide_dialog", None) is not None)

    def _update_busy_reason(self) -> str:
        """녹화·GIF 변환·저장·스크롤 캡처 중에는 업데이트를 시작하지 않고 이유를 돌려준다."""
        recorder = getattr(self, "_recorder", None)
        if recorder is not None:
            if getattr(recorder, "is_converting", lambda: False)():
                return "GIF로 바꾸는 중이라 업데이트를 시작하지 않았어요. 변환이 끝난 뒤에 다시 눌러 주세요."
            if getattr(recorder, "is_saving", lambda: False)():
                return "녹화를 저장하는 중이라 업데이트를 시작하지 않았어요. 저장이 끝난 뒤에 다시 눌러 주세요."
            if getattr(recorder, "is_active", lambda: False)():
                return "녹화 중이라 업데이트를 시작하지 않았어요. 녹화를 멈춘 뒤에 다시 눌러 주세요."
        if getattr(self, "_scroll_controller", None) is not None:
            return "스크롤 캡처 중이라 업데이트를 시작하지 않았어요. 캡처가 끝난 뒤에 다시 눌러 주세요."
        preview = getattr(self, "_preview", None)
        if (getattr(self, "_ocr_worker", None) is not None or getattr(self, "_capture_pending", False)
                or getattr(self, "_color_active", False)
                or (preview is not None and preview.isVisible())
                or getattr(self, "_guide_dialog", None) is not None):
            return "다른 작업 중이라 업데이트를 시작하지 않았어요. 작업이 끝난 뒤에 다시 눌러 주세요."
        return ""

    def _save_for_update(self) -> bool:
        """설치 프로그램을 띄우기 전에 설정을 저장한다. 저장하지 못하면 False (업데이트를 멈추고 앱을 켜 둔다)."""
        try:
            return bool(self._save_data())
        except OSError:
            return False

    def _show_update_refused(self, reason: str) -> None:
        log.warning("update refused: %s", reason)
        self._last_update_refusal = reason
        Toast.show_text(reason, duration_ms=4200)

    def _on_update_result(self, d: dict) -> None:
        if self._quitting:
            return
        kind = d.get("kind")
        manual = bool(d.get("manual"))
        if manual and self._settings_dialog is not None:
            self._settings_dialog.set_checking(False)
        if kind == "error":
            # 시작할 때 자동으로 하는 확인이라 오프라인이면 조용히 넘어간다.
            log.info("update check failed: %s", d.get("reason", ""))
            if manual:
                text = str(d.get("message") or "업데이트를 확인하지 못했습니다.")
                if self._settings_dialog is not None:
                    self._settings_dialog.show_status(text)
                else:
                    Toast.show_text(text, duration_ms=2600)
            return
        if kind == "uptodate":
            if manual:
                text = f"최신 버전({VERSION})을 쓰고 있습니다."
                if self._settings_dialog is not None:
                    self._settings_dialog.show_status(text)
                else:
                    Toast.show_text(text, duration_ms=2600, done=True)
            return
        if kind == "killswitch":
            log.info("update notice: kind=killswitch reason=%s", d.get("reason", ""))
            self._show_update_notice(d)
            return
        if kind == "install_error":
            self._update_installing = False
            log.info("update notice: kind=install_error reason=%s", d.get("reason", ""))
            self._show_update_notice(d)
            return
        if kind in ("new_version", "force_update", "manual_update"):
            prefs = load_alert_prefs(update_prefs_path())
            if not should_show_update_alert(d, prefs, manual=manual):
                return
            log.info("update notice: kind=%s reason=%s", kind, d.get("reason", ""))
            d = dict(d)
            if not d.get("manual_url") and not d.get("download_url"):
                d["manual_url"] = f"https://github.com/{update_product.REPOSITORY}/releases/latest"
            self._update_info = dict(d)
            self._last_update_info = dict(d)
            latest = str(d.get("latest") or "").strip()
            if (kind in ("new_version", "force_update") and latest
                    and in_app_update_available() and self._update.signed_result(latest) is None):
                # 서명된 목록이 이 버전을 가리키는지 먼저 조용히 본다. 아니면 처음부터 공식 페이지 안내만 보인다.
                self._update.probe(latest, lambda r=dict(d): self._on_update_result(r))
                return
            in_app = (kind in ("new_version", "force_update")
                      and self._update.usable_for(latest))
            self._show_update_notice(d, in_app=in_app)

    def _show_update_notice(self, d: dict, in_app: bool = False) -> None:
        """녹화·캡처 화면에 안내 창이 끼어들지 않게 작업이 끝난 뒤 보여 준다."""
        if self._update_busy():
            QTimer.singleShot(3000, lambda: self._show_update_notice(d, in_app))
            return
        result = dict(d)
        if in_app:
            result["in_app"] = True
        box = build_notice(result, VERSION)
        box.exec()
        clicked = box.clickedButton()
        if clicked is None or self._quitting:
            return
        if clicked is box.download_button:
            if in_app:
                self._begin_update(str(d.get("latest") or ""))
        elif clicked is box.snooze_button:
            self._change_update_prefs(snooze_update_alerts)
        elif clicked is box.skip_button:
            self._change_update_prefs(skip_update_version, d.get("latest"))

    def _begin_update(self, latest: str) -> None:
        reason = self._update.start(latest)
        if reason:
            self._show_update_refused(reason)
            return
        self._update_target = latest
        self._update_installing = False
        self._downloading_toast_shown = False

    def _show_update_ready(self, info: dict) -> None:
        if self._update_busy():
            QTimer.singleShot(3000, lambda: self._show_update_ready(info))
            return
        box = build_install_confirm(self._update_info)
        box.exec()
        clicked = box.clickedButton()
        if clicked is not box.install_button or self._quitting:
            self._update.cancel()
            return
        reason = self._update.confirm_install(minimized=False)
        if reason:
            self._show_update_refused(reason)
            return
        self._update_installing = True

    def _on_update_flow_state(self, state: str, info: dict) -> None:
        if self._quitting:
            return
        label = f"v{self._update_target}" if self._update_target else "새 버전"
        if state == "checking":
            Toast.show_text(f"{label} 업데이트 파일을 확인하는 중…", duration_ms=1800)
        elif state == "downloading":
            if not self._downloading_toast_shown:
                self._downloading_toast_shown = True
                Toast.show_text(f"{label} 내려받는 중… 준비되면 설치할지 물어봅니다", duration_ms=3000)
        elif state == "ready":
            self._downloading_toast_shown = False
            self._show_update_ready(info)
        elif state == "installing":
            self._update_installing = True
            Toast.show_text("설치 프로그램을 여는 중…", duration_ms=2000)
        elif state == "handed_off":
            self._update_installing = True
            self.quit()
        elif state == "cancelled":
            self._downloading_toast_shown = False
        elif state == "failed":
            self._update_installing = False
            self._downloading_toast_shown = False
            code = str(info.get("code") or "unknown")
            if code == "changed":
                self._update.forget_signed()
                self.check_updates_now()
                return
            message = str(info.get("message") or "업데이트를 마치지 못했어요.")
            log.error("in-app update failed (%s): %s", code, message)
            manual_url = str(self._last_update_info.get("manual_url")
                             or self._last_update_info.get("download_url") or "")
            if not manual_url:
                manual_url = f"https://github.com/{update_product.REPOSITORY}/releases/latest"
            self._show_update_notice({"kind": "install_error", "message": message,
                                      "manual_url": manual_url})

    def _announce_update_outcome(self) -> None:
        """지난 앱 안 업데이트 시도의 결과를 한 번 알린다(설치판일 때만, 시도 기록이 있을 때만)."""
        outcome = self._update.announce_outcome()
        if outcome == "done":
            Toast.show_text(f"v{VERSION}으로 업데이트했어요 · 설정과 기록은 그대로예요",
                            duration_ms=4200, done=True)
        elif outcome == "unfinished":
            version = self._update.unfinished
            self._update_target = version
            self._show_update_resume(version)

    def _show_update_resume(self, version: str) -> None:
        if self._update_busy():
            QTimer.singleShot(3000, lambda: self._show_update_resume(version))
            return
        manual_url = f"https://github.com/{update_product.REPOSITORY}/releases/latest"
        box = build_resume_notice(version, manual_url)
        box.exec()
        clicked = box.clickedButton()
        if clicked is box.resume_button and not self._quitting:
            self._resume_update()

    def _resume_update(self) -> None:
        reason = self._update.resume()
        if reason:
            self._show_update_refused(reason)
            return
        self._update_installing = True
        self.quit()

    def _sync_prtsc_route(self) -> bool:
        """PrtSc를 단축키로 쓰는 동안만 Windows의 PrtSc 연결을 끈다. 실패하면 False."""
        settings = self._data.setdefault("settings", {})
        wanted = "<print_screen>" in self._current_hotkey_bindings().values()
        if "unknown" in settings.get("prtsc_original", {}):
            # 기록이 손상돼 원래 값을 알 수 없다. 추측해서 지우거나 바꾸지 않고 지금 값을 둔다.
            log.warning("saved PrtSc value is unusable, leaving Windows as it is")
            settings.pop("prtsc_original")
            self._save_data()
            if get_prtsc_routes_to_snipping() is False:
                Toast.show_text("PrtSc의 원래 Windows 설정을 알 수 없어 그대로 두었습니다\n"
                                "도크 우클릭 메뉴에서 Windows 기본으로 되돌릴 수 있습니다", duration_ms=5000)
        if not wanted:
            # 더 쓰지 않거나, 지난번에 복원하지 못하고 꺼진 경우
            self._restore_prtsc_on_exit()
            return True
        if "prtsc_original" not in settings:
            # 원래 값을 읽고 파일에 적는 데까지 성공해야 바꾼다. 아니면 되돌릴 방법이 없다.
            try:
                original = read_snipping_route_raw()
            except OSError:
                log.exception("reading the PrtSc value failed")
                return False
            settings["prtsc_original"] = prtsc_record(original)
            if not self._save_data():
                settings.pop("prtsc_original")
                return False
            self._prtsc_original = original
        if not disable_snipping_route():
            log.warning("PrtSc route could not be disabled")
            if not self._prtsc_taken_over:
                settings.pop("prtsc_original", None)
                self._save_data()
            return False
        self._prtsc_taken_over = True
        self._prtsc_restored = False
        return True

    def take_over_prtsc_key(self) -> None:
        """도크 우클릭 메뉴에서 호출. PrtSc를 부분캡처로 바인딩하고 OS 라우팅 끔."""
        already = get_prtsc_routes_to_snipping() is False
        hotkeys = self._current_hotkey_bindings()
        previous = hotkeys.get("region", "")
        hotkeys["region"] = "<print_screen>"
        if not self._sync_prtsc_route():
            hotkeys["region"] = previous
            self._save_data()
            Toast.show_text("PrtSc 설정을 바꾸지 못했습니다 · 원래 설정은 그대로입니다", duration_ms=3000)
            return
        self._save_data()
        hk_ok = self._apply_hotkeys(hotkeys)
        if not hk_ok:
            Toast.show_text(
                "PrtSc 설정은 변경됐지만 단축키 등록 실패 — 단축키 설정에서 재시도",
                duration_ms=3400,
            )
            return
        suffix = "" if already else "\n(즉시 안 되면 Windows 한 번 재로그인)"
        Toast.show_text(f"PrtSc로 부분 캡처합니다{suffix}", duration_ms=3000, done=True)

    def show_about_dialog(self) -> None:
        """버전 + 진단 정보 + 로그 폴더 바로가기."""
        diag = collect_diagnostics(self._recorder.last_encoder())
        msg = ui.MessageBox("정보 / 진단", version_string(), diag, self._settings_dialog)
        copy_btn = msg.addButton("진단 정보 복사", QMessageBox.ActionRole)
        open_logs_btn = msg.addButton("로그 폴더 열기", QMessageBox.ActionRole)
        close_btn = msg.addButton("닫기", QMessageBox.RejectRole)
        msg.setEscapeButton(close_btn)
        msg.setDefaultButton(close_btn)
        msg.exec()
        clicked = msg.clickedButton()
        if clicked is copy_btn:
            QApplication.clipboard().setText(f"{version_string()}\n\n{diag}")
            Toast.show_text("진단 정보를 복사했습니다", duration_ms=1600, done=True)
        elif clicked is open_logs_btn:
            try:
                os.startfile(str(logs_dir()))
            except Exception:
                log.exception("logs folder open failed")
                Toast.show_text("로그 폴더 열기 실패")

    def release_prtsc_key(self) -> None:
        """PrtSc를 Windows 기본(Snipping Tool)으로 되돌리고 region 핫키를 기본값으로 복원."""
        ok = enable_snipping_route()
        if not ok:
            Toast.show_text("Windows 설정 복원 실패", duration_ms=2400)
            return
        settings = self._data.setdefault("settings", {})
        hotkeys = settings.setdefault("hotkeys", dict(default_hotkeys()))
        defaults = default_hotkeys()
        for action, combo in list(hotkeys.items()):
            if combo == "<print_screen>":
                hotkeys[action] = defaults.get(action, "")
        settings.pop("prtsc_original", None)
        self._save_data()
        hk_ok = self._apply_hotkeys(hotkeys)
        # 사용자가 명시적으로 되돌렸으므로 안전망 복원은 더 할 필요 없음.
        self._prtsc_taken_over = False
        self._prtsc_restored = True
        if not hk_ok:
            Toast.show_text(
                "복원됐지만 단축키 재등록 실패 — 단축키 설정에서 재시도", duration_ms=3000
            )
            return
        Toast.show_text("PrtSc를 Windows 기본으로 되돌렸습니다", duration_ms=2400, done=True)

    def _restore_prtsc_on_exit(self) -> None:
        """종료 안전망: 우리가 PrtSc 라우팅을 껐다면 시작 시점의 원래 값으로 복원.

        atexit과 quit() 양쪽에서 호출될 수 있으므로 중복 실행을 막는다.
        Qt가 이미 내려간 atexit 단계에서도 동작하도록 Toast 등 UI는 쓰지 않는다."""
        if self._prtsc_restored or not self._prtsc_taken_over:
            return
        self._prtsc_restored = True
        try:
            if restore_snipping_route(self._prtsc_original):
                self._prtsc_taken_over = False
                self._data["settings"].pop("prtsc_original", None)
                save_data(self._data)
        except Exception:
            # 종료 경로 — 실패해도 예외를 더 위로 던지지 않는다.
            # 파일에 남은 원래 값으로 다음 실행 때 다시 복원한다.
            pass

    def _current_hotkey_bindings(self) -> dict:
        settings = self._data.setdefault("settings", {})
        bindings = settings.get("hotkeys")
        defaults = default_hotkeys()
        if not isinstance(bindings, dict):
            bindings = dict(defaults)
            settings["hotkeys"] = bindings
        else:
            for k, v in defaults.items():
                bindings.setdefault(k, v)
            settings["hotkeys"] = bindings
        return bindings

    def _on_hotkey(self, action: str) -> None:
        if self._update_installing:
            return
        if action in ("record", "gif") and self._recorder.is_active():
            self._stop_recording()
            return
        # 설정 창에서 키를 눌러 보는 중이다. 여기서 캡처를 열면 모달 창에 막혀 조작할 수 없다.
        if self._hotkey_dialog_open:
            return
        # 설정·진단·업데이트 창도 모달이라 고르는 화면이 뜨면 화면만 덮고 눌리지 않는다. 고를 것이 없는 전체 캡처는 된다.
        if action != "full" and QApplication.activeModalWidget() is not None:
            Toast.show_text("열려 있는 창을 닫은 뒤 다시 해 주세요", duration_ms=2600)
            return
        handler = {
            "region": self.start_region_capture,
            "full": self.start_full_capture,
            "window": self.start_window_capture,
            "scroll": self.start_scroll_capture,
            "record": self.start_record_video,
            "gif": self.start_record_gif,
            "color": self.start_color_pick,
            "distance": self.start_distance_measure,
            "ocr": self.start_ocr_capture,
        }.get(action)
        if handler:
            handler()

    def _apply_hotkeys(self, bindings: dict) -> bool:
        """전역 단축키를 다시 등록하고, 실제로 등록된 것만 트레이 메뉴에 적는다."""
        ok = self._hotkeys.restart(bindings)
        self._tray.set_hotkeys(self._hotkeys.registered)
        return ok

    def open_hotkey_dialog(self) -> None:
        current = dict(self._current_hotkey_bindings())
        dlg = HotkeyDialog(current, self._settings_dialog)
        self._hotkey_dialog_open = True
        try:
            accepted = dlg.exec() == HotkeyDialog.Accepted
        finally:
            self._hotkey_dialog_open = False
        if not accepted:
            return
        new_bindings = dlg.result_bindings()
        settings = self._data.setdefault("settings", {})
        settings["hotkeys"] = new_bindings
        saved = self._save_data()
        route_ok = self._sync_prtsc_route()
        if self._apply_hotkeys(new_bindings):
            if self._hotkeys.rejected:
                Toast.show_text(self._rejected_hotkeys_text(), duration_ms=4000)
            elif not route_ok:
                Toast.show_text("단축키 저장됨 · Windows의 PrtSc 설정은 바꾸지 못했습니다",
                                duration_ms=3000)
            elif saved:
                Toast.show_text("단축키를 저장했습니다", duration_ms=1500, done=True)
        else:
            Toast.show_text("저장은 됐지만 단축키 등록 실패 — 로그 확인", duration_ms=3000)

    def _hide_dock(self) -> None:
        self._dock.hide_all()
        if self._panel.isVisible():
            self._panel.hide()
            self._panel_visible = False

    def bring_to_front(self) -> None:
        if self._dock.is_tucked():
            self._dock.peek()
        elif not self._dock.isVisible():
            self._dock.show_anchored()
        else:
            self._dock.raise_()

    def toggle_dock(self) -> None:
        if self._dock.is_shown():
            self._hide_dock()
        else:
            self._dock.show_anchored()

    def _on_dock_tucked(self) -> None:
        if self._panel.isVisible():
            self._panel.hide_animated()
            self._panel_visible = False
        if self._color_active:
            self._stop_color_pick()

    def _on_dock_clicked(self, key: str) -> None:
        if self._update_installing:
            return
        if key in ("record", "gif") and self._recorder.is_active():
            self._stop_recording()
            return
        if key == "region":
            self.start_region_capture()
        elif key == "full":
            self.start_full_capture()
        elif key == "window":
            self.start_window_capture()
        elif key == "scroll":
            self.start_scroll_capture()
        elif key == "record":
            self.start_record_video()
        elif key == "gif":
            self.start_record_gif()
        elif key == "distance":
            self.start_distance_measure()
        elif key == "ocr":
            self.start_ocr_capture()
        elif key == "color":
            if self._color_active:
                self._stop_color_pick()
            else:
                self.start_color_pick()
        elif key == "settings":
            self.open_settings()
        elif key == "layout":
            self._toggle_dock_layout()
        else:
            Toast.show_text("준비 중인 기능")

    def _stop_color_pick(self) -> None:
        if self._color_overlay.isVisible():
            self._color_overlay.hide()
        self._color_active = False
        self._dock.set_active("color", False)
        self._dock.set_auto_tuck_paused(False)

    def _toggle_dock_layout(self) -> None:
        if self._panel.isVisible():
            self._panel.hide()
            self._panel_visible = False
        if self._color_active:
            self._stop_color_pick()
        self._dock.toggle_orientation()

    def _begin_shared_overlay(self, mode: str) -> None:
        """공유 RegionCaptureOverlay 시그널을 모드별 핸들러로 재연결 후 begin."""
        ov = self._shared_region_overlay
        if self._overlay_signals_bound:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                for sig in (ov.captured, ov.region_selected, ov.cancelled):
                    try:
                        sig.disconnect()
                    except (TypeError, RuntimeError):
                        pass
        self._overlay_signals_bound = True
        if mode == "region":
            ov.captured.connect(self._on_region_captured)
            ov.cancelled.connect(self._on_region_cancelled)
        elif mode == "scroll":
            ov.region_selected.connect(self._on_scroll_region_picked)
            ov.cancelled.connect(self._on_capture_overlay_cancelled)
        elif mode == "ocr":
            ov.captured.connect(self._on_ocr_region_picked)
            ov.cancelled.connect(self._on_capture_overlay_cancelled)
        elif mode == "record":
            ov.region_selected.connect(self._on_record_region_picked)
            ov.cancelled.connect(self._on_record_overlay_cancelled)
        elif mode == "gif":
            ov.region_selected.connect(self._on_gif_region_picked)
            ov.cancelled.connect(self._on_record_overlay_cancelled)
        # region/ocr은 픽셀을 grab하므로 프리즈 프레임(레이스 없음),
        # record/gif/scroll은 rect만 필요해서 라이브 화면 유지
        require_excluded = self._recorder.is_active() and not self._recorder.is_saving()
        shown = ov.begin(freeze=mode in ("region", "ocr"), require_excluded=require_excluded)
        if shown == 0 and require_excluded:
            Toast.show_text("고르는 화면이 녹화에 찍히므로 열지 않았습니다 · 녹화를 멈춘 뒤 다시 해 주세요",
                            duration_ms=2600)

    def _selection_would_be_filmed(self, every_screen: bool = False) -> bool:
        """고르는 화면을 녹화에서 뺄 수 없는 Windows(10 2004 미만)면, 녹화 중인 화면에서는 열지 않는다."""
        if not self._recorder.is_active() or self._recorder.is_saving():
            return False
        region = self._record_region_rect
        if not every_screen and region is not None:
            screens = list(QGuiApplication.screens())
            if not screens:
                screen = active_screen_info()[1]
                screens = [screen] if screen is not None else []
            if not any(screen.geometry().intersects(region) for screen in screens):
                return False
        excluded = exclude_from_capture(self._shared_region_overlay)
        if not excluded:
            excluded = region_capture_module.exclude_from_capture(self._shared_region_overlay)
        if excluded:
            return False
        Toast.show_text("고르는 화면이 녹화에 찍히므로 열지 않았습니다 · 녹화를 멈춘 뒤 다시 해 주세요",
                        duration_ms=2600)
        return True

    def start_region_capture(self) -> None:
        if self._update_installing or self._selection_would_be_filmed():
            return
        if self._color_active:
            self._stop_color_pick()
        self._hide_dock_for_capture()
        QTimer.singleShot(80, lambda: self._begin_shared_overlay("region"))

    def _on_region_captured(self, image: QImage) -> None:
        self._restore_after_capture()
        self._deliver_capture(image, kind="region", label="부분 캡처 저장 완료")

    def _on_region_cancelled(self) -> None:
        self._restore_after_capture()

    def _restore_after_capture(self) -> None:
        self._capture_pending = False
        if self._recorder.is_active():
            return
        self._dock.show_anchored()
        if self._dock.is_pinned() and getattr(
            self, "_panel_was_visible_before_capture", False
        ):
            self._open_panel(animated=False)

    def _hide_dock_for_capture(self) -> None:
        self._capture_pending = True
        self._panel_was_visible_before_capture = self._panel.isVisible()
        self._dock.hide_all()
        if self._panel.isVisible():
            self._panel.hide()

    def _on_capture_overlay_cancelled(self) -> None:
        self._restore_after_capture()

    def _deliver_capture(self, image: QImage, kind: str, label: str) -> None:
        # mss grab 실패(잠금 화면/보안 데스크톱 등)는 None으로 흘러올 수 있다.
        if image is None or image.isNull():
            Toast.show_text("캡처 실패")
            return
        QApplication.clipboard().setImage(image)
        path = save_image(image, kind=kind)
        self._preview.show_capture(
            image, path, label=label,
            saved_elsewhere=path is not None and saved_elsewhere(path),
        )

    def start_full_capture(self) -> None:
        if self._update_installing:
            return
        if self._color_active:
            self._stop_color_pick()
        self._hide_dock_for_capture()
        # 사용자가 보고 있는(커서가 있는) 모니터를 캡처. 도크는 다른 모니터에
        # 있을 수 있으므로 도크 기준이 아니다.
        screen = (
            QGuiApplication.screenAt(QCursor.pos())
            or self._dock.screen()
            or QGuiApplication.primaryScreen()
        )
        QTimer.singleShot(140, lambda s=screen: self._do_full_capture(s))

    def _do_full_capture(self, screen) -> None:
        try:
            img = capture_screen_image(screen)
        except Exception:
            self._restore_after_capture()
            Toast.show_text("전체 캡처 실패")
            return
        self._restore_after_capture()
        self._deliver_capture(img, kind="full", label="전체 캡처 저장 완료")

    def start_window_capture(self) -> None:
        if self._update_installing or self._selection_would_be_filmed(every_screen=True):
            return
        if self._color_active:
            self._stop_color_pick()
        self._hide_dock_for_capture()
        QTimer.singleShot(80, self._window_session.begin)

    def _on_window_captured(self, image: QImage) -> None:
        self._restore_after_capture()
        self._deliver_capture(image, kind="window", label="창 캡처 저장 완료")

    def start_distance_measure(self) -> None:
        if self._update_installing or self._selection_would_be_filmed():
            return
        if self._color_active:
            self._stop_color_pick()
        self._hide_dock_for_capture()
        QTimer.singleShot(80, self._distance_overlay.begin)

    def _on_distance_measured(self, dx: int, dy: int, dist: float) -> None:
        text = f"{int(round(dist))} px ({abs(dx)} × {abs(dy)})"
        QApplication.clipboard().setText(text)
        self._restore_after_capture()
        Toast.show_text(f"{text} · 복사했습니다", done=True)

    def start_scroll_capture(self) -> None:
        if self._update_installing or self._selection_would_be_filmed():
            return
        if self._color_active:
            self._stop_color_pick()
        self._hide_dock_for_capture()
        Toast.show_text("스크롤 캡처 영역을 드래그로 선택하세요", duration_ms=2200)
        QTimer.singleShot(180, lambda: self._begin_shared_overlay("scroll"))

    def _on_scroll_region_picked(self, rect: QRect, screen) -> None:
        # PIL·numpy 는 스크롤 캡처를 처음 쓸 때만 읽는다(시작 시간).
        from .scroll_capture import ScrollCaptureController
        if self._scroll_controller is not None:
            try:
                self._scroll_controller.cancel()
            except Exception:
                pass
        self._scroll_controller = ScrollCaptureController(rect, screen)
        self._scroll_controller.finished.connect(self._on_scroll_finished)
        self._scroll_controller.cancelled.connect(self._on_scroll_cancelled)
        self._scroll_controller.progress.connect(self._on_scroll_progress)
        self._scroll_controller.start()

    def _on_scroll_progress(self, count: int) -> None:
        if count > 1 and count % 4 == 0:
            Toast.show_text(f"스크롤 캡처 중 · {count}장", duration_ms=900)

    def _on_scroll_finished(self, image: QImage, complete: bool, hit_limit: bool) -> None:
        self._scroll_controller = None
        self._restore_after_capture()
        label = ("스크롤 캡처 · 끝까지 담지 못함" if hit_limit else
                 "스크롤 캡처 저장 완료" if complete else "스크롤 캡처 · 이어진 곳 확인 필요")
        self._deliver_capture(image, kind="scroll", label=label)
        notes = []
        if hit_limit:
            from .scroll_capture import MAX_FRAMES
            notes.append(f"페이지를 끝까지 담지 못했습니다 · 한 번에 담는 {MAX_FRAMES}장을 다 썼습니다\n"
                         "나머지는 이어지는 곳부터 다시 캡처해 주세요")
        if not complete:
            notes.append("겹치는 곳을 확신할 수 없는 곳은 주황색 선으로 표시하고 모두 남겼습니다\n"
                         "선 앞뒤로 같은 내용이 또 나오거나 빠진 곳이 있을 수 있습니다")
        if notes:
            Toast.show_text("\n".join(notes), duration_ms=6000 * len(notes))

    def _on_scroll_cancelled(self, reason: str) -> None:
        self._scroll_controller = None
        self._restore_after_capture()
        Toast.show_text(reason, duration_ms=2600)

    def start_ocr_capture(self) -> None:
        if self._update_installing or self._selection_would_be_filmed():
            return
        if not ocr_available():
            Toast.show_text("이 시스템에서 Windows OCR을 사용할 수 없습니다")
            return
        if self._color_active:
            self._stop_color_pick()
        self._hide_dock_for_capture()
        Toast.show_text("OCR 할 영역을 드래그로 선택", duration_ms=2000)
        QTimer.singleShot(180, lambda: self._begin_shared_overlay("ocr"))

    def _on_ocr_region_picked(self, image: QImage) -> None:
        try:
            from .ocr_engine import OcrWorker
        except Exception:
            OcrWorker = None
        if OcrWorker is None:
            self._restore_after_capture()
            Toast.show_text("OCR 모듈 없음")
            return
        # 이전 OCR 워커가 아직 돌고 있으면 안전하게 떼어낸다 (threads.release 참고).
        self._detach_ocr_worker()
        worker = OcrWorker(image)
        self._ocr_worker = worker
        worker.finished_ok.connect(self._on_ocr_done)
        worker.failed.connect(self._on_ocr_failed)
        Toast.show_text("글자를 읽는 중…", duration_ms=1200)
        worker.start()
        self._restore_after_capture()

    def _detach_ocr_worker(self) -> None:
        """진행 중인 OCR 워커를 안전하게 분리한다.

        시그널을 끊어 콜백이 더는 안 오게 하고, 인터럽션을 요청한 뒤 잠깐 기다린다.
        끝나지 않으면 threads.release가 끝날 때까지 붙잡아 둔다."""
        worker, self._ocr_worker = self._ocr_worker, None
        if worker is None:
            return
        for sig in (worker.finished_ok, worker.failed):
            try:
                sig.disconnect()
            except (RuntimeError, TypeError):
                pass
        worker.requestInterruption()
        release(worker, 2000)

    def _release_ocr_worker(self) -> None:
        # 신호는 스레드가 끝나기 직전에 온다.
        worker, self._ocr_worker = self._ocr_worker, None
        release(worker)

    def _on_ocr_done(self, text: str) -> None:
        self._release_ocr_worker()
        if not text:
            Toast.show_text("글자를 찾지 못했습니다")
            return
        QApplication.clipboard().setText(text)
        Toast.show_text(f"글자 {len(text)}자를 복사했습니다", done=True)
        from .ocr_result_dialog import OcrResultDialog
        dlg = OcrResultDialog(text)
        self._ocr_dialog = dlg  # GC 방지 참조 (WA_DeleteOnClose가 정리)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_ocr_failed(self, message: str) -> None:
        self._release_ocr_worker()
        Toast.show_text(message or "OCR 실패")

    def start_record_video(self) -> None:
        self._begin_record_flow(mode="mp4", overlay_mode="record",
                                hint="녹화할 영역을 드래그로 선택")

    def start_record_gif(self) -> None:
        self._begin_record_flow(mode="gif", overlay_mode="gif",
                                hint="GIF로 녹화할 영역을 드래그로 선택")

    def _toggle_record_video(self) -> None:
        if self._recorder.is_active():
            self._stop_recording()
        else:
            self.start_record_video()

    def _toggle_record_gif(self) -> None:
        if self._recorder.is_active():
            self._stop_recording()
        else:
            self.start_record_gif()

    def _begin_record_flow(self, mode: str, overlay_mode: str, hint: str) -> None:
        if self._update_installing:
            return
        if self._recorder.is_active():
            Toast.show_text("이미 녹화 중입니다 · 정지 후 다시 시도")
            return
        if self._color_active:
            self._stop_color_pick()
        self._record_mode = mode
        self._recorder.check_encoders()
        self._hide_dock_for_capture()
        Toast.show_text(hint, duration_ms=1800)
        QTimer.singleShot(160, lambda om=overlay_mode: self._begin_shared_overlay(om))

    def _on_record_region_picked(self, rect: QRect, screen) -> None:
        self._start_recording_with_rect(rect, screen, mode="mp4")

    def _on_gif_region_picked(self, rect: QRect, screen) -> None:
        self._start_recording_with_rect(rect, screen, mode="gif")

    def _start_recording_with_rect(self, rect: QRect, screen, mode: str) -> None:
        self._record_region_rect = QRect(rect)
        region = RecordRegion.from_qrect(rect, screen)
        err = self._recorder.start(region, mode=mode)
        if err is not None:
            self._record_mode = None
            self._record_region_rect = None
            self._dock.reset_active()
            self._restore_after_capture()
            Toast.show_text(err, duration_ms=3200)

    def _on_record_overlay_cancelled(self) -> None:
        self._record_mode = None
        self._dock.reset_active()
        self._restore_after_capture()

    def _on_recording_started(self) -> None:
        if self._record_mode:
            self._dock.set_active("record", self._record_mode == "mp4")
            self._dock.set_active("gif", self._record_mode == "gif")
            self._record_pill.show_for(self._record_mode, self._record_region_rect)

    def _stop_recording(self) -> None:
        if self._recorder.is_active():
            Toast.show_text("녹화를 멈췄습니다 · 저장하는 중…", duration_ms=1400)
            self._record_pill.show_saving()
        self._recorder.stop()

    def _on_recording_finished(self, path, kind: str, kept=None) -> None:
        self._record_mode = None
        self._record_region_rect = None
        self._dock.reset_active()
        self._record_pill.hide_pill()
        self._restore_after_capture()
        label = "GIF 저장됨" if kind == "gif" else "녹화 저장됨"
        where = ""
        if saved_elsewhere(Path(path)):
            where = f"\n지정한 폴더를 쓸 수 없어 다른 곳에 저장됨: {Path(path).parent}"
        if kept is not None:
            where += f"\nGIF가 온전한지 확신할 수 없어 원본 영상도 남겼습니다: {kept}"
        earlier, broken = self._recorder.earlier_videos, self._left_over_videos_text()
        if earlier:
            where += (f"\n녹화 도중 인코더가 바뀌어 영상이 {1 + len(earlier)}개입니다. 앞부분: "
                      + ", ".join(map(str, earlier)))
        where += broken
        Toast.show_text(f"{label}\n{Path(path).name}{where}",
                        duration_ms=8000 if kept or earlier or broken else 4000 if where else 2600, done=True)
        reveal_in_explorer(Path(path))
        if self._quit_after_recording:
            self.quit()

    def _left_over_videos_text(self) -> str:
        """열리지 않는 조각과 아직 다시 묶지 못한 영상을 정상 영상과 나누어 알린다."""
        text = ""
        if self._recorder.broken_videos:
            text += ("\n열리지 않는 조각은 영상으로 쓸 수 없지만 지우지 않고 남겼습니다: "
                     + ", ".join(map(str, self._recorder.broken_videos)))
        if self._recorder.unfinished_videos:
            text += ("\n길이 정보를 바로잡지 못한 영상이 있습니다. 다음에 켤 때 다시 합니다: "
                     + ", ".join(map(str, self._recorder.unfinished_videos)))
        return text

    def _on_recordings_recovered(self, found) -> None:
        notes = {"whole": "", "partial": " · 끝부분이 없을 수 있음", "damaged": " · 열리지 않을 수 있음",
                 "left": " · 저장 폴더로 옮기지 못해 그대로 둠"}
        folder = found[0][0].parent
        # 폴더가 다른 영상은 어디 있는지 알 수 있게 전체 경로를 쓴다.
        lines = [f"{path.name if path.parent == folder else path}{notes[state]}" for path, state in found[:3]]
        if len(found) > 3:
            lines.append(f"외 {len(found) - 3}개")
        Toast.show_text("지난번에 마치지 못한 녹화를 남겨 두었습니다\n" + "\n".join([str(folder), *lines]),
                        duration_ms=8000)
        # 그대로 둔 영상은 켤 때마다 알리므로 탐색기까지 열지는 않는다.
        moved = [path for path, state in found if state != "left"]
        if moved:
            reveal_in_explorer(moved[0])

    def _on_recording_failed(self, message: str, kept=None) -> None:
        self._record_mode = None
        self._record_region_rect = None
        self._dock.reset_active()
        self._record_pill.hide_pill()
        self._restore_after_capture()
        message = message or "녹화 실패"
        if kept is not None:
            message += f"\n녹화한 영상은 남겨 두었습니다: {kept}"
            reveal_in_explorer(Path(kept))
        earlier = self._recorder.earlier_videos
        if earlier:
            message += "\n인코더가 바뀌기 전에 녹화한 영상도 남겨 두었습니다: " + ", ".join(map(str, earlier))
        leftovers = self._left_over_videos_text()
        message += leftovers
        if self._quit_after_recording:
            # 저장하고 종료하기로 했는데 저장하지 못했으므로, 조용히 꺼지지 않고 알린다.
            self._quit_after_recording = False
            message += "\n종료하지 않았습니다"
        Toast.show_text(message, duration_ms=8000 if kept or earlier or leftovers else 3200)

    def start_color_pick(self) -> None:
        if self._update_installing:
            return
        if self._selection_would_be_filmed():
            self._dock.set_active("color", False)  # 누르면서 켜진 단추를 되돌린다
            return
        if self._dock.is_tucked():
            self._dock.peek()
        self._dock.set_auto_tuck_paused(True)
        if not self._panel.isVisible():
            self._open_panel(animated=True)
        self._color_active = True
        self._dock.set_active("color", True)
        QTimer.singleShot(50, lambda: self._color_active and self._color_overlay.begin())

    def _on_color_picked(self, hex_value: str) -> None:
        clipboard = QApplication.clipboard()
        clipboard.setText(hex_value)
        self._record_color(hex_value)
        Toast.show_text(f"{hex_value} 복사했습니다", done=True)

    def _on_color_cancelled(self) -> None:
        self._color_active = False
        self._dock.set_active("color", False)
        self._dock.set_auto_tuck_paused(False)

    def _record_color(self, hex_value: str) -> None:
        hex_value = hex_value.upper()
        palette: List[str] = list(self._data.get("palette", []))
        palette = [c for c in palette if c.upper() != hex_value]
        palette.insert(0, hex_value)
        palette = palette[:PALETTE_MAX_HISTORY]
        self._data["palette"] = palette
        self._save_data()
        self._panel.set_palette(palette)

    def _on_palette_swatch_clicked(self, hex_value: str) -> None:
        QApplication.clipboard().setText(hex_value)

    def _on_palette_swatch_removed(self, hex_value: str) -> None:
        hex_upper = hex_value.upper()
        palette = [c for c in self._data.get("palette", []) if c.upper() != hex_upper]
        self._data["palette"] = palette
        self._save_data()
        self._panel.set_palette(palette)
        Toast.show_text(f"{hex_upper} 색을 지웠습니다", done=True)

    def _open_panel(self, animated: bool) -> None:
        dock_geom = self._dock.geometry()
        edge = self._dock.edge()
        panel_w = self._panel.width()

        if edge in ("left", "right"):
            panel_h = PANEL_HEIGHT
            panel_y = dock_geom.y()
            if edge == "right":
                panel_x = dock_geom.x() - panel_w - PANEL_GAP
            else:
                panel_x = dock_geom.x() + dock_geom.width() + PANEL_GAP
        else:
            panel_h = PANEL_HEIGHT
            panel_x = dock_geom.x() + (dock_geom.width() - panel_w) // 2
            if edge == "top":
                panel_y = dock_geom.y() + dock_geom.height() + PANEL_GAP
            else:
                panel_y = dock_geom.y() - panel_h - PANEL_GAP

        screen = self._dock.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            panel_y = max(avail.y() + 8, min(panel_y, avail.bottom() - panel_h - 7))
        target = QRect(panel_x, panel_y, panel_w, panel_h)
        self._panel.setFixedHeight(panel_h)
        self._panel.show_at(target, animated=animated, from_side=edge)
        self._panel_visible = True

    def _collapse_panel(self) -> None:
        self._panel.hide_animated()
        self._panel_visible = False
        if self._color_active:
            self._stop_color_pick()

    def _on_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            None,
            "팔레트 내보내기",
            "ssakkimchi-palette.txt",
            "텍스트 (*.txt)",
        )
        if not path:
            return
        try:
            # 덮어쓰다 실패해도 사용자가 고른 기존 파일이 비지 않게 한다.
            write_text(Path(path), "".join(f"{c}\n" for c in self._data.get("palette", [])))
            Toast.show_text("팔레트를 내보냈습니다", done=True)
        except OSError:
            Toast.show_text("내보내기 실패")

    def _recording_lets_quit(self) -> bool:
        """녹화 중이면 저장할지 묻는다. 지금 종료해도 되면 True."""
        if not self._recorder.is_active():
            return True
        converting = self._recorder.is_converting()
        if self._quit_after_recording and not converting:
            Toast.show_text("녹화를 저장하고 있습니다 · 끝나면 종료합니다", duration_ms=2000)
            return False
        if self._quit_prompt_open:
            return False
        saving = self._recorder.is_saving()
        box = ui.MessageBox(f"{APP_NAME} 종료")
        box.setText("녹화를 저장하는 중입니다" if saving else "녹화 중입니다")
        box.setInformativeText("저장이 끝나면 앱을 종료할까요?" if saving
                               else "지금까지 녹화한 내용을 저장하고 앱을 종료할까요?")
        save = box.addButton("저장하고 종료", QMessageBox.AcceptRole)
        stay = box.addButton("종료하지 않기" if saving else "계속 녹화", QMessageBox.RejectRole)
        # 변환은 오래 걸리거나 멈출 수 있으므로, 원본만 남기고 나갈 길을 둔다.
        leave = None
        if converting:
            box.setText("녹화를 GIF로 바꾸는 중입니다")
            box.setInformativeText("변환이 끝나면 앱을 종료할까요?\n기다리지 않으면 원본 영상을 남기고, "
                                   "다음에 켤 때 저장 폴더에 두고 알려 드립니다.")
            leave = box.addButton("원본 영상만 남기고 종료", QMessageBox.DestructiveRole)
        box.setDefaultButton(save)
        box.setEscapeButton(stay)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        exclude_from_capture(box)  # 묻는 창이 녹화에 찍히지 않게
        self._quit_prompt_open = True
        # 고르는 사이에 변환이 끝나도 "원본 영상만 남기고 종료"를 지킬 수 있게 원본을 붙잡아 둔다.
        self._recorder.hold_source(True)
        leaving = False
        try:
            box.exec()
            leaving = leave is not None and box.clickedButton() is leave
        finally:
            self._quit_prompt_open = False
            if not leaving:
                self._recorder.hold_source(False)
        if leaving:
            return True
        if box.clickedButton() is not save:
            return False
        if not self._recorder.is_active():  # 묻는 동안 저장이 끝났다
            return True
        self._quit_after_recording = True
        self._stop_recording()
        return False

    def quit(self) -> None:
        if self._quitting or not self._recording_lets_quit():
            return
        self._quitting = True
        try:
            # 작업이 끝나기를 기다리던 업데이트 파일을 치운다. 설치가 시작됐으면 아무 일도 하지 않는다.
            self._update.cancel()
        except Exception:
            log.exception("pending update cleanup failed")
        try:
            self._restore_prtsc_on_exit()
        except Exception:
            pass
        try:
            self._detach_ocr_worker()
        except Exception:
            pass
        try:
            self._recorder.cancel()
        except Exception:
            pass
        try:
            # 스크롤 캡처/스티칭이 진행 중이면 워커까지 정리 (QThread 파괴 크래시 방지)
            if self._scroll_controller is not None:
                self._scroll_controller.cancel()
        except Exception:
            pass
        try:
            self._record_pill.hide_pill()
        except Exception:
            pass
        try:
            self._shared_region_overlay.dismiss()
        except Exception:
            pass
        try:
            self._dock.hide_all()
        except Exception:
            pass
        try:
            if self._guide_dialog is not None:
                self._guide_dialog.close()
        except Exception:
            pass
        try:
            if not self._update_installing:
                self._show_exit_ad()
        except Exception:
            log.exception("exit ad failed")
        self._hotkeys.stop()
        self._tray.hide()
        QApplication.quit()

    def _show_exit_ad(self) -> None:
        from .exit_ad import ExitAdDialog, BANNER_ENABLED
        if not BANNER_ENABLED:
            return
        dlg = ExitAdDialog()
        dlg.exec()
