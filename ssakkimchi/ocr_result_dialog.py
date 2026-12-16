"""OCR 결과 확인/수정 다이얼로그.

modeless(show)로 띄워 화면 원본과 대조하며 오인식을 고칠 수 있게 한다.
클립보드 자동 복사는 app.py에서 이미 끝난 상태 — 여기의 [전체 복사]는
수정본을 다시 복사하는 용도.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPlainTextEdit

from . import ui
from .toast import Toast
from .tokens import COLORS, RADIUS


class OcrResultDialog(ui.Dialog):
    def __init__(self, text: str, parent=None) -> None:
        super().__init__("OCR 결과", resizable=True, parent=parent)
        # 앱에 메인 창이 없어 뒤로 깔리기 쉬움 + 화면과 대조하는 용도라 항상 위
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setMinimumSize(340, 280)
        self.resize(540, 420)

        self.body.addWidget(ui.label(f"{len(text)}자 인식됨 · 고친 뒤 다시 복사할 수 있습니다",
                                     14, 560, "mute", wrap=True))
        self.body.addSpacing(12)

        self._edit = QPlainTextEdit()
        self._edit.setFont(ui.font(16))
        self._edit.setPlainText(text)
        self._edit.setTabChangesFocus(True)
        self._edit.setAccessibleName("인식한 글자")
        self._edit.setProperty("ring", RADIUS["input"])
        self._edit.setStyleSheet(
            f"QPlainTextEdit {{ background: {COLORS['field']}; color: {COLORS['ink']};"
            f" border: 1px solid {COLORS['input_line']}; border-radius: {RADIUS['input']}px; padding: 10px 11px; }}")
        self.body.addWidget(self._edit, 1)
        self.body.addSpacing(16)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        close_btn = ui.button("닫기", "soft", 44, px=16)
        close_btn.clicked.connect(self.close)
        row.addWidget(close_btn)
        copy_btn = ui.button("전체 복사", "black", 44, px=16)
        copy_btn.clicked.connect(self._copy_all)
        row.addWidget(copy_btn)
        self.body.addLayout(row)
        self._edit.setFocus()

    def _copy_all(self) -> None:
        QApplication.clipboard().setText(self._edit.toPlainText())
        Toast.show_text("복사했습니다", duration_ms=1200, done=True)
