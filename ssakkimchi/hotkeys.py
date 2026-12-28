import ctypes
from typing import Dict, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from .logging_setup import get_logger

try:
    from pynput import keyboard as _pkb
except Exception:
    _pkb = None


log = get_logger("hotkeys")


_KEY_ALIASES = {
    "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
    "ctrl_l": "ctrl", "ctrl_r": "ctrl",
    "shift_l": "shift", "shift_r": "shift",
    "cmd_l": "cmd", "cmd_r": "cmd",
}


def split_combo(combo: str) -> list:
    """'+' 로 나눈다. 빈 자리는 + 키 자체다: 'Ctrl++' → ['Ctrl', '+']."""
    parts, start = [], 0
    for i, ch in enumerate(combo):
        if ch == "+" and i != start:
            parts.append(combo[start:i].strip())
            start = i + 1
    if start < len(combo):
        parts.append(combo[start:].strip())
    return [p for p in parts if p]


def _parse_combo_to_keyset(combo: str) -> frozenset:
    """'<ctrl>+<shift>+1' or 'Alt+1' → frozenset({'ctrl','shift','1'})."""
    keys = set()
    for p in split_combo(combo):
        if len(p) > 2 and p.startswith("<") and p.endswith(">"):
            p = p[1:-1]
        keys.add(p.lower())
    return frozenset(keys)


def combo_keyset(combo: str) -> frozenset:
    """같은 키 조합인지 비교하는 기준. 순서와 별칭이 달라도 같은 키 집합이면 같다.
    pynput은 Ctrl+Shift+1과 Shift+Ctrl+1을 같은 조합으로 읽는다."""
    keys = set()
    for p in split_combo(combo or ""):
        low = p.lower()
        if len(low) > 2 and low.startswith("<") and low.endswith(">"):
            low = low[1:-1]
        low = _QT_TO_PYNPUT_ALIAS.get(low, low)
        keys.add(_KEY_ALIASES.get(low, low))
    return frozenset(keys)


class HotkeyTester(QObject):
    """단일 단축키 동작 검증. 5초 동안 raw key listener로 매칭.

    메인 HotkeyManager와 무관하게 작동. 부수 효과: 사용자가 누른 키가
    시스템의 다른 hotkey도 fire시킬 수 있음 (우리 메인 등 포함).
    """

    result = Signal(bool)

    def __init__(self, target_combo: str, timeout_ms: int = 5000) -> None:
        super().__init__()
        self._combo = target_combo
        self._hotkey = None
        self._matched = False
        self._listener = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(timeout_ms)
        self._timer.timeout.connect(self._on_timeout)

    def start(self) -> bool:
        if _pkb is None or not self._combo:
            self.result.emit(False)
            return False
        try:
            # 실제 등록(GlobalHotKeys)과 같은 방식으로 비교한다.
            self._hotkey = _pkb.HotKey(_pkb.HotKey.parse(self._combo), self._on_match)
            self._listener = _pkb.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
            self._listener.start()
        except Exception:
            self.result.emit(False)
            return False
        self._timer.start()
        return True

    def cancel(self) -> None:
        self._stop_quietly()

    def _on_press(self, key) -> None:
        # Ctrl+S의 S는 제어 문자로 들어온다. canonical이 원래 글자로 되돌린다.
        listener = self._listener
        if listener is not None:
            self._hotkey.press(listener.canonical(key))

    def _on_release(self, key) -> None:
        listener = self._listener
        if listener is not None:
            self._hotkey.release(listener.canonical(key))

    def _on_match(self) -> None:
        if self._matched:
            return
        self._matched = True
        self._stop_quietly()
        self.result.emit(True)

    def _on_timeout(self) -> None:
        if not self._matched:
            self._stop_quietly()
            self.result.emit(False)

    def _stop_quietly(self) -> None:
        self._timer.stop()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None


# 아래 이름은 모두 pynput의 Key 이름이다. 다른 이름으로 저장하면 등록되지 않는다.
_MODIFIERS = {"ctrl", "shift", "alt", "cmd"}
_NAMED_KEYS = {
    *(f"f{n}" for n in range(1, 25)),
    "esc", "tab", "space", "enter", "backspace",
    "delete", "up", "down", "left", "right",
    "home", "end", "page_up", "page_down", "insert",
    "print_screen", "scroll_lock", "pause", "caps_lock", "num_lock", "menu",
}

# 글을 쓸 때 누르는 키. 혼자(또는 Shift만 함께) 등록하면 타이핑할 때마다 캡처된다.
_TYPING_KEYS = {"space", "enter", "backspace"}

_QT_TO_PYNPUT_ALIAS = {
    "print": "print_screen",
    "sysreq": "print_screen",
    "scrolllock": "scroll_lock",
    "capslock": "caps_lock",
    "numlock": "num_lock",
    "pgup": "page_up",
    "pgdown": "page_down",
    "ins": "insert",
    "del": "delete",
    "return": "enter",
    "meta": "cmd",
    # v1.0.7까지 저장하던 이름 (pynput이 모르는 값)
    "pageup": "page_up",
    "pagedown": "page_down",
}

_PYNPUT_TO_QT_ALIAS = {
    "print_screen": "Print",
    "scroll_lock": "ScrollLock",
    "caps_lock": "CapsLock",
    "num_lock": "NumLock",
    "page_up": "PgUp",
    "page_down": "PgDown",
    "insert": "Ins",
    "delete": "Del",
    "cmd": "Meta",
}


def qt_to_pynput(seq_str: str) -> str:
    out = []
    for p in split_combo(seq_str or ""):
        low = p.lower()
        if len(low) > 2 and low.startswith("<") and low.endswith(">"):
            low = low[1:-1]
        if low == "backtab":  # Qt는 Shift+Tab을 Backtab으로 적는다
            out += [k for k in ("<shift>", "<tab>") if k not in out]
            continue
        low = _QT_TO_PYNPUT_ALIAS.get(low, low)
        out.append(f"<{low}>" if low in _MODIFIERS or low in _NAMED_KEYS else low)
    return "+".join(out)


def normalize_combo(combo: str) -> str:
    """예전 버전이 저장한 이름을 지금 이름으로 바꾼다. 올바른 값은 그대로 둔다."""
    return qt_to_pynput(combo)


def pynput_to_qt(combo: str) -> str:
    out = []
    for clean in split_combo(combo or ""):
        if len(clean) > 2 and clean.startswith("<") and clean.endswith(">"):
            clean = clean[1:-1]
        if clean in _PYNPUT_TO_QT_ALIAS:
            out.append(_PYNPUT_TO_QT_ALIAS[clean])
        elif clean in _MODIFIERS or clean in _NAMED_KEYS:
            out.append(clean.capitalize())
        elif len(clean) == 1 and clean.isalpha():
            out.append(clean.upper())
        else:
            out.append(clean)
    return "+".join(out)


def is_registrable(combo: str) -> bool:
    """전역 단축키로 등록할 수 있는 조합인지. 조합키만 있는 값은 안 되고,
    글자·숫자처럼 타이핑에 쓰는 키는 Ctrl/Alt/Win과 함께여야 한다."""
    keys = combo_keyset(combo)
    main = keys - _MODIFIERS
    if not main:
        return False
    if not keys & {"ctrl", "alt", "cmd"} and any(len(k) == 1 or k in _TYPING_KEYS for k in main):
        return False
    if _pkb is None:
        return True
    try:
        _pkb.HotKey.parse(combo)
        return True
    except Exception:
        return False


_MODIFIER_VKS = {"ctrl": (0x11, 0xA2, 0xA3), "shift": (0x10, 0xA0, 0xA1), "alt": (0x12, 0xA4, 0xA5), "cmd": (0x5B, 0x5C)}
_KEY_DOWN_MESSAGES = (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN


def _modifiers_down() -> set:
    """지금 키보드에서 정말 눌려 있는 조합키."""
    state = ctypes.windll.user32.GetAsyncKeyState
    return {name for name, vks in _MODIFIER_VKS.items() if any(state(vk) & 0x8000 for vk in vks)}


class HotkeyManager(QObject):
    triggered = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._listener: Optional[object] = None
        self.rejected: list = []  # 마지막 start()에서 등록하지 못한 동작
        self.duplicates: list = []  # 그중 같은 조합을 여러 동작에 쓴 조합
        self.registered: Dict[str, str] = {}  # 지금 작동하는 동작 → 조합
        self._held: Optional[set] = None  # 마지막 키를 누른 순간 정말 눌려 있던 조합키

    def start(self, bindings: Dict[str, str]) -> bool:
        """전역 핫키 등록. 하나라도 등록되면 True.

        잘못된 조합 문자열 1개 때문에 전체가 죽지 않도록, 조합별로
        검증해서 나쁜 것만 건너뛴다. 건너뛴 동작은 rejected에 남긴다.
        같은 조합을 여러 동작에 쓴 경우는 어느 동작도 등록하지 않는다(조용히 덮어쓰지 않는다)."""
        self.rejected, self.registered, self.duplicates = [], {}, []
        if _pkb is None:
            log.error("pynput unavailable — global hotkeys disabled")
            return False
        cleaned: Dict[str, str] = {}
        for action, combo in bindings.items():
            combo = (combo or "").strip()
            if combo:
                cleaned[action] = combo
        counts: Dict[frozenset, int] = {}
        first_combo: Dict[frozenset, str] = {}
        for combo in cleaned.values():
            sig = combo_keyset(combo)
            counts[sig] = counts.get(sig, 0) + 1
            first_combo.setdefault(sig, combo)
        mapping, actions = {}, {}
        for action, combo in cleaned.items():
            sig = combo_keyset(combo)
            if counts[sig] > 1:
                log.warning("duplicate hotkey %r for %s — skipped", combo, action)
                self.rejected.append(action)
                if first_combo[sig] not in self.duplicates:
                    self.duplicates.append(first_combo[sig])
                continue
            if not is_registrable(combo):
                log.warning("invalid hotkey %r for %s — skipped", combo, action)
                self.rejected.append(action)
                continue
            mapping[combo] = self._make_emitter(action, combo)
            actions[action] = combo
        if not mapping:
            log.warning("no valid hotkey bindings to register")
            return False
        try:
            self._listener = _pkb.GlobalHotKeys(mapping, win32_event_filter=self._note_held)
            self._listener.start()
        except Exception:
            log.exception("GlobalHotKeys start failed")
            self._listener = None
            return False
        self.registered = actions
        return True

    def restart(self, bindings: Dict[str, str]) -> bool:
        self.stop()
        return self.start(bindings)

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def _note_held(self, msg, data) -> bool:
        if msg in _KEY_DOWN_MESSAGES:
            pressed = {name for name, vks in _MODIFIER_VKS.items() if data.vkCode in vks}
            self._held = _modifiers_down() | pressed  # 지금 누르는 키는 아직 눌린 상태로 나오지 않는다
        return True

    def _make_emitter(self, action: str, combo: str):
        needed = combo_keyset(combo) & _MODIFIERS

        def _emit():
            # Ctrl+Alt+Del 같은 보안 화면에서 뗀 키는 알림이 오지 않아 pynput은 계속 눌린 줄 안다.
            if self._held is None or needed <= self._held:
                self.triggered.emit(action)
        return _emit
