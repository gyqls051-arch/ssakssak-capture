"""처음 사용 안내. 처음 켤 때 한 번만 뜨고 설정에서 다시 열 수 있다."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import ui
from .actions import ACTIONS, default_hotkeys
from .hotkeys import pynput_to_qt
from .paths import display_folder
from .tokens import COLORS

WIDTH = 520


class KeyCap(QLabel):
    """단축키 글쇠 모양."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setAlignment(Qt.AlignCenter)
        self.setFont(ui.font(13, 760))
        width = max(28, QFontMetrics(self.font()).horizontalAdvance(text) + 20)
        self.setFixedSize(width, 28)
        self.setStyleSheet(
            f"QLabel {{ color: {COLORS['ink']}; background: {COLORS['soft']};"
            f" border: 1px solid {COLORS['line_strong']}; border-radius: 7px;"
            f" padding: 0 9px; }}")


class GuideDialog(ui.Dialog):
    folder_requested = Signal()

    def __init__(self, folder: Optional[Path] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__("이렇게 쓰면 돼요", parent=parent)
        self.setFixedWidth(WIDTH)
        self.body.setSpacing(6)

        defaults = default_hotkeys()
        picks = [a for a in ACTIONS if a.key in ("region", "full", "window", "scroll")]
        shortcuts = QVBoxLayout()
        shortcuts.setSpacing(8)
        for action in picks:
            row = QHBoxLayout()
            row.setSpacing(6)
            name = ui.label(action.label, 15, 700)
            name.setFixedWidth(96)
            row.addWidget(name)
            keys = pynput_to_qt(defaults[action.key]).split("+")
            for i, key in enumerate(keys):
                if i:
                    row.addWidget(ui.label("+", 13, 560, "mute"))
                cap = KeyCap(key)
                cap.setAccessibleName(f"{action.label} {key}")
                row.addWidget(cap)
            row.addStretch(1)
            shortcuts.addLayout(row)
        self.body.addLayout(shortcuts)

        self.body.addSpacing(8)
        self.body.addWidget(ui.label("캡처하면 바로 복사되고, 폴더에도 저장돼요", 15, 760, wrap=True))
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        text = display_folder(folder) if folder is not None else "저장 폴더를 확인할 수 없음"
        self.folder_label = ui.ElidedLabel(text, 14)
        if folder is not None:
            self.folder_label.setToolTip(str(folder))
        self.folder_label.setAccessibleName(f"저장 폴더 {folder}" if folder is not None else "저장 폴더")
        folder_row.addWidget(self.folder_label, 1)
        self.folder_button = ui.button("저장 폴더 열기", "line", icon="folder")
        self.folder_button.clicked.connect(self.folder_requested.emit)
        folder_row.addWidget(self.folder_button)
        self.body.addLayout(folder_row)

        self.body.addSpacing(8)
        self.body.addWidget(ui.label("끌 때는 도크의 X", 15, 760))

        self.body.addSpacing(8)
        foot = QHBoxLayout()
        foot.addStretch(1)
        self.ok_button = ui.button("시작하기", "black", 44, px=16)
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        foot.addWidget(self.ok_button)
        self.body.addLayout(foot)
        self.ok_button.setFocus()
