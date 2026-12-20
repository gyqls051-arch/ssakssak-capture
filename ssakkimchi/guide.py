"""처음 사용 안내. 처음 켤 때 한 번만 뜨고 설정에서 다시 열 수 있다."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from . import ui
from .actions import ACTIONS, default_hotkeys
from .hotkeys import pynput_to_qt
from .tokens import APP_NAME

WIDTH = 520


def _shortcut_line() -> str:
    """기본 단축키 안내. actions.py 의 기본값에서 만든다."""
    defaults = default_hotkeys()
    picks = [a for a in ACTIONS if a.key in ("region", "full", "window", "scroll")]
    return " · ".join(f"{a.label} {pynput_to_qt(defaults[a.key])}" for a in picks)


class GuideDialog(ui.Dialog):
    folder_requested = Signal()

    def __init__(self, folder: Optional[Path] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__("처음 사용 안내", parent=parent)
        self.setFixedWidth(WIDTH)
        self.body.setSpacing(6)

        def section(title: str) -> None:
            self.body.addSpacing(8)
            self.body.addWidget(ui.label(title, 15, 840))

        def line(text: str, color: str = "ink") -> None:
            self.body.addWidget(ui.label(text, 14, 560, color, wrap=True))

        self.body.addWidget(ui.label(
            "도크는 화면 가장자리에 떠 있고, 트레이 아이콘에도 남아 있습니다.", 15, 760))

        section("기본 단축키")
        line(_shortcut_line())
        line("지금 쓰는 단축키와 다를 수 있습니다. 설정 → 단축키에서 확인하거나 바꿀 수 있습니다.", "mute")

        section("캡처하기")
        line("부분 캡처: 마우스가 있는 모니터 한 화면 안에서 드래그합니다. Esc·우클릭으로 취소합니다.")
        line("창 캡처: 캡처할 창에 마우스를 올리고 클릭합니다. Esc·우클릭으로 취소합니다.")
        line("캡처한 그림은 클립보드에 복사되고, 저장 폴더에 PNG 파일로도 저장됩니다.")

        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        self.folder_label = ui.ElidedLabel(str(folder) if folder is not None else "저장 폴더를 확인할 수 없음", 14)
        self.folder_label.setAccessibleName(f"저장 폴더 {folder}" if folder is not None else "저장 폴더")
        folder_row.addWidget(self.folder_label, 1)
        self.folder_button = ui.button("저장 폴더 열기", "line", icon="folder")
        self.folder_button.clicked.connect(self.folder_requested.emit)
        folder_row.addWidget(self.folder_button)
        self.body.addLayout(folder_row)

        section("도크와 트레이")
        line("도크를 닫아도 트레이 아이콘에 남습니다. 트레이 아이콘을 누르면 도크를 다시 엽니다.")
        line(f"완전히 끄려면 도크 우클릭 또는 트레이 우클릭 → '{APP_NAME} 종료'를 누릅니다.")
        line("단축키가 동작하지 않으면 다른 앱과 겹칠 수 있습니다. "
             "설정 → 단축키 → 테스트로 확인한 뒤 다른 키로 바꿔 주세요.", "mute")
        self.body.addSpacing(8)

        foot = QHBoxLayout()
        foot.addWidget(ui.label("이 안내는 설정 → 처음 안내에서 다시 볼 수 있습니다.", 13, 560, "mute"))
        foot.addStretch(1)
        self.ok_button = ui.button("확인", "black", 44, px=16)
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        foot.addWidget(self.ok_button)
        self.body.addLayout(foot)
        self.ok_button.setFocus()
