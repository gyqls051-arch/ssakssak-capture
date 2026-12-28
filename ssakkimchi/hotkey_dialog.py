from typing import Dict, List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QKeySequenceEdit,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import ui
from .actions import action_labels, default_hotkeys
from .hotkeys import HotkeyTester, combo_keyset, is_registrable, pynput_to_qt, qt_to_pynput
from .tokens import COLORS, RADIUS


ACTION_LABELS: List[Tuple[str, str]] = action_labels()


class _Row(QWidget):
    def __init__(self, label: str, qt_seq: str, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(8)

        name = ui.label(label, 15, 710)
        name.setFixedWidth(92)
        layout.addWidget(name)

        self.edit = QKeySequenceEdit()
        self.edit.setKeySequence(QKeySequence(qt_seq))
        self.edit.setMaximumSequenceLength(1)
        self.edit.setFixedHeight(44)
        self.edit.setMinimumWidth(120)
        self.edit.setAccessibleName(f"{label} 단축키")
        self.edit.setProperty("ring", RADIUS["input"])
        field = self.edit.findChild(QLineEdit)
        field.setFont(ui.font(16))
        field.setPlaceholderText("키를 누르세요")
        field.setFixedHeight(44)
        self.edit.setStyleSheet(
            f"QLineEdit {{ background: {COLORS['field']}; color: {COLORS['ink']};"
            f" border: 1px solid {COLORS['input_line']}; border-radius: {RADIUS['input']}px; padding: 0 14px; }}")
        layout.addWidget(self.edit, 1)

        self.status = ui.label("", 16, 760)
        self.status.setFixedWidth(18)
        self.status.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status)

        self.test_btn = ui.button("테스트", "soft")
        self.test_btn.setToolTip("5초 안에 이 키를 눌러 동작 확인")
        self.test_btn.setAccessibleName(f"{label} 테스트")
        layout.addWidget(self.test_btn)

        clear = ui.button("지우기", "line")
        clear.setAccessibleName(f"{label} 단축키 지우기")
        clear.clicked.connect(self.edit.clear)
        layout.addWidget(clear)

        self._tester = None
        self.test_btn.clicked.connect(self._run_test)

    def qt_value(self) -> str:
        return self.edit.keySequence().toString(QKeySequence.PortableText)

    def _show_status(self, mark: str, color: str, tip: str) -> None:
        self.status.setText(mark)
        self.status.setStyleSheet(f"color: {COLORS[color]}; background: transparent;")
        self.status.setToolTip(tip)
        self.status.setAccessibleName(tip)

    def mark_invalid(self, invalid: bool) -> None:
        self._show_status("✗" if invalid else "", "error", "전역 단축키로 쓸 수 없는 키" if invalid else "")

    def _run_test(self) -> None:
        combo = qt_to_pynput(self.qt_value())
        if not combo:
            self._show_status("·", "mute", "키가 비어 있음")
            return
        self.test_btn.setEnabled(False)
        self.test_btn.setText("누르세요")
        self._show_status("", "mute", "5초 동안 이 단축키를 눌러보세요")
        self._tester = HotkeyTester(combo, timeout_ms=5000)
        self._tester.result.connect(self._on_test_result)
        if not self._tester.start():
            self._on_test_result(False)

    def _on_test_result(self, ok: bool) -> None:
        self.test_btn.setEnabled(True)
        self.test_btn.setText("테스트")
        if ok:
            self._show_status("✓", "success", "정상 작동")
        else:
            self._show_status("✗", "error", "5초 안에 키 입력 못 받음 — 다른 앱과 충돌 가능")
        self._tester = None


class HotkeyDialog(ui.Dialog):
    def __init__(self, current: Dict[str, str], parent=None) -> None:
        super().__init__("단축키 설정", parent=parent)
        self.body.addWidget(ui.label(
            "입력란을 클릭하고 원하는 키를 누르세요 (Ctrl, Shift, Alt 조합 가능).\n"
            "[테스트]를 누르면 5초 동안 그 키 입력을 받아 동작하는지 확인합니다.\n"
            "다른 앱과 키가 겹치면 테스트에서 확인되지 않습니다. 그때는 다른 키로 바꿔 주세요.",
            14, 560, "mute", wrap=True))
        self.body.addSpacing(8)

        rows = QWidget()
        rows.setObjectName("hotkeyRows")
        column = QVBoxLayout(rows)
        column.setContentsMargins(0, 2, 0, 2)
        column.setSpacing(0)
        self._rows: Dict[str, _Row] = {}
        for action, label in ACTION_LABELS:
            row = _Row(label, pynput_to_qt(current.get(action, "")))
            self._rows[action] = row
            column.addWidget(row)

        # 낮은 화면에서는 줄만 스크롤하고 저장 단추는 늘 보이게 둔다.
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.NoFocus)
        scroll.setWidget(rows)
        scroll.setStyleSheet("QScrollArea, QWidget#hotkeyRows { background: transparent; }")
        screen = QGuiApplication.primaryScreen()
        room = screen.availableGeometry().height() - 230 if screen is not None else 2000
        wanted = rows.sizeHint()
        scroll.setFixedHeight(min(wanted.height(), max(120, room)))
        scroll.setMinimumWidth(max(500, wanted.width() + (14 if wanted.height() > room else 0)))
        self.body.addWidget(scroll)
        self.body.addSpacing(16)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        reset = ui.button("기본값으로 초기화", "line", 44)
        reset.clicked.connect(self._reset_defaults)
        cancel = ui.button("취소", "soft", 44, px=16)
        cancel.clicked.connect(self.reject)
        save = ui.button("저장", "black", 44, px=16)
        save.clicked.connect(self._on_accept)
        save.setDefault(True)
        foot.addWidget(reset)
        foot.addStretch(1)
        foot.addWidget(cancel)
        foot.addWidget(save)
        self.body.addLayout(foot)
        save.setFocus()

    def _reset_defaults(self) -> None:
        box = ui.MessageBox("단축키 초기화", "모든 단축키를 기본값으로 되돌릴까요?",
                            "지금 정한 키가 Alt+숫자로 바뀝니다. [저장]을 눌러야 적용됩니다.", self)
        reset = box.addButton("되돌리기", QMessageBox.AcceptRole)
        cancel = box.addButton("취소", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() is not reset:
            return
        defaults = default_hotkeys()
        for action, row in self._rows.items():
            qt_seq = pynput_to_qt(defaults.get(action, ""))
            row.edit.setKeySequence(QKeySequence(qt_seq))

    def _on_accept(self) -> None:
        bindings = self._collect_bindings()
        invalid = [a for a, combo in bindings.items() if combo and not is_registrable(combo)]
        for action, row in self._rows.items():
            row.mark_invalid(action in invalid)
        if invalid:
            self._tell(
                "쓸 수 없는 단축키",
                "저장하지 않았습니다",
                "전역 단축키로 등록할 수 없는 키가 있습니다.\n\n"
                + "\n".join(f"• {self._label_for(a)} → {pynput_to_qt(bindings[a])}" for a in invalid)
                + "\n\n✗ 표시된 줄을 다른 키로 바꾸거나 비워 주세요.\n"
                "글자, 숫자, Space 같은 키는 Ctrl, Alt, Win 중 하나와 함께 써야 합니다.",
            )
            return
        conflicts = self._find_conflicts(bindings)
        if conflicts:
            lines = [
                f"• {' / '.join(self._label_for(a) for a in actions)} → {pynput_to_qt(combo)}"
                for combo, actions in conflicts.items()
            ]
            self._tell(
                "단축키 충돌",
                "저장하지 않았습니다",
                "같은 키 조합이 여러 도구에 지정되어 있습니다.\n\n"
                + "\n".join(lines)
                + "\n\n하나만 남기고 비워주세요.",
            )
            return
        self._final_bindings = bindings
        self.accept()

    def _tell(self, title: str, heading: str, detail: str) -> None:
        box = ui.MessageBox(title, heading, detail, self)
        box.setEscapeButton(box.addButton("확인", QMessageBox.AcceptRole))
        box.exec()

    def _collect_bindings(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for action, row in self._rows.items():
            out[action] = qt_to_pynput(row.qt_value())
        return out

    @staticmethod
    def _find_conflicts(bindings: Dict[str, str]) -> Dict[str, List[str]]:
        seen: Dict[frozenset, List[Tuple[str, str]]] = {}
        for action, combo in bindings.items():
            if not combo:
                continue
            seen.setdefault(combo_keyset(combo), []).append((combo, action))
        return {items[0][0]: [a for _, a in items]
                for items in seen.values() if len(items) > 1}

    @staticmethod
    def _label_for(action: str) -> str:
        for key, label in ACTION_LABELS:
            if key == action:
                return label
        return action

    def result_bindings(self) -> Dict[str, str]:
        if hasattr(self, "_final_bindings"):
            return self._final_bindings
        return self._collect_bindings()
