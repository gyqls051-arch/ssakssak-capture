from typing import Callable

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QSystemTrayIcon

from .hotkeys import pynput_to_qt
from .icons import app_icon
from .tokens import APP_NAME
from .ui import Menu


class TrayController:
    def __init__(
        self,
        on_toggle_dock: Callable[[], None],
        on_region: Callable[[], None],
        on_color: Callable[[], None],
        on_quit: Callable[[], None],
        on_record: Callable[[], None] | None = None,
        on_gif: Callable[[], None] | None = None,
        on_update_settings: Callable[[], None] | None = None,
        on_full: Callable[[], None] | None = None,
        on_window: Callable[[], None] | None = None,
    ) -> None:
        self._tray = QSystemTrayIcon()
        self._tray.setIcon(app_icon())
        self._tray.setToolTip(APP_NAME)

        menu = Menu()

        toggle = QAction("도크 보이기 / 숨기기", menu)
        toggle.triggered.connect(on_toggle_dock)
        menu.addAction(toggle)

        menu.addSeparator()

        self._actions = {}
        if on_full is not None:
            full = QAction("전체 캡처", menu)
            full.triggered.connect(on_full)
            menu.addAction(full)
            self._actions["full"] = full
        if on_window is not None:
            window = QAction("창 캡처", menu)
            window.triggered.connect(on_window)
            menu.addAction(window)
            self._actions["window"] = window

        region = QAction("부분 캡처", menu)
        region.triggered.connect(on_region)
        menu.addAction(region)
        self._actions["region"] = region

        color = QAction("색 추출", menu)
        color.triggered.connect(on_color)
        menu.addAction(color)
        self._actions["color"] = color

        if on_record is not None:
            record = QAction("화면 녹화 (시작/정지)", menu)
            record.triggered.connect(on_record)
            menu.addAction(record)
            self._actions["record"] = record

        if on_gif is not None:
            gif = QAction("GIF 녹화 (시작/정지)", menu)
            gif.triggered.connect(on_gif)
            menu.addAction(gif)
            self._actions["gif"] = gif

        menu.addSeparator()

        if on_update_settings is not None:
            update = QAction("설정 · 업데이트…", menu)
            update.triggered.connect(on_update_settings)
            menu.addAction(update)

        quit_action = QAction(f"{APP_NAME} 종료", menu)
        quit_action.triggered.connect(on_quit)
        menu.addAction(quit_action)

        self._menu = menu
        self._tray.setContextMenu(menu)
        self._on_toggle = on_toggle_dock
        self._tray.activated.connect(self._on_activated)
        self._tray.show()

    def set_hotkeys(self, bindings: dict) -> None:
        """작동하는 단축키를 메뉴 오른쪽에 적는다. 없으면 비운다."""
        for key, action in self._actions.items():
            name, combo = action.text().split("\t")[0], pynput_to_qt(bindings.get(key, ""))
            action.setText(f"{name}\t{combo}" if combo else name)

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.DoubleClick or reason == QSystemTrayIcon.Trigger:
            self._on_toggle()

    def hide(self) -> None:
        self._tray.hide()
