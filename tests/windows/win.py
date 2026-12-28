"""실제 Windows 화면을 다루는 도우미: 창 찾기, 마우스·키보드 입력, 화면 읽기."""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import time
from ctypes import wintypes

for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
except OSError:
    pass

ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
ULONG_PTR = ctypes.c_size_t


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ULONG_PTR)]


class _Key(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ULONG_PTR)]


class _Both(ctypes.Union):
    _fields_ = [("mi", _Mouse), ("ki", _Key)]


class _Input(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _Both)]


def _send(item: _Input) -> None:
    if user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(_Input)) != 1:
        raise OSError(f"SendInput failed ({ctypes.get_last_error()})")


VK = {"alt": 0xA4, "ctrl": 0xA2, "shift": 0xA0, "esc": 0x1B, "print": 0x2C, "enter": 0x0D}


def key(name: str, down: bool) -> None:
    vk = VK.get(name) or ord(name.upper())
    extended = 1 if name == "print" else 0
    scan = user32.MapVirtualKeyW(vk, 0)
    _send(_Input(1, _Both(ki=_Key(vk, scan, extended | (0 if down else 2), 0, 0))))


def press(*names: str) -> None:
    for n in names:
        key(n, True)
        time.sleep(0.04)
    for n in reversed(names):
        key(n, False)
        time.sleep(0.04)


def move(x: int, y: int) -> None:
    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    nx, ny = (x * 65536 + w // 2) // w + (0 if x == 0 else 0), (y * 65536 + h // 2) // h
    _send(_Input(0, _Both(mi=_Mouse(nx, ny, 0, 0x8001, 0, 0))))
    if cursor() != (x, y):
        user32.SetCursorPos(x, y)


def cursor() -> tuple[int, int]:
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def button(flags: int, data: int = 0) -> None:
    _send(_Input(0, _Both(mi=_Mouse(0, 0, data & 0xFFFFFFFF, flags, 0, 0))))


def click(x: int, y: int) -> None:
    move(x, y)
    time.sleep(0.12)
    button(2)
    time.sleep(0.06)
    button(4)


def drag(x0: int, y0: int, x1: int, y1: int) -> None:
    move(x0, y0)
    time.sleep(0.15)
    button(2)
    for i in range(1, 9):
        move(x0 + (x1 - x0) * i // 8, y0 + (y1 - y0) * i // 8)
        time.sleep(0.03)
    time.sleep(0.1)
    button(4)


def wheel(notches: int) -> None:
    button(0x0800, 120 * notches)


def rect_of(hwnd: int, frame: bool = True) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    if not frame or dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def windows(pid: int | None = None, visible: bool = True) -> list[dict]:
    out: list[dict] = []

    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(owner))
        if (pid is None or owner.value == pid) and (not visible or user32.IsWindowVisible(wintypes.HWND(hwnd))):
            title, cls = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(wintypes.HWND(hwnd), title, 512)
            user32.GetClassNameW(wintypes.HWND(hwnd), cls, 256)
            out.append({"hwnd": hwnd, "pid": owner.value, "title": title.value, "class": cls.value,
                        "rect": rect_of(hwnd)})
        return True

    user32.EnumWindows(ENUM(each), 0)
    return out


def wait_for(test, seconds: float, step: float = 0.1):
    end = time.monotonic() + seconds
    while True:
        value = test()
        if value or time.monotonic() > end:
            return value
        time.sleep(step)


def close(hwnd: int) -> None:
    user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)


_UIA = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$cond = New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ProcessIdProperty, PID_HERE)
$found = [Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children, $cond)
$rows = foreach ($top in $found) {
  foreach ($e in @($top) + @($top.FindAll([Windows.Automation.TreeScope]::Descendants, [Windows.Automation.Condition]::TrueCondition))) {
    $c = $e.Current; $r = $c.BoundingRectangle
    if ($c.Name -and -not $r.IsEmpty) { @{ name = $c.Name; type = $c.ControlType.ProgrammaticName; x = [int]$r.X; y = [int]$r.Y; w = [int]$r.Width; h = [int]$r.Height } }
  }
}
ConvertTo-Json -Compress -InputObject @($rows)
"""


def controls(pid: int) -> list[dict]:
    """그 프로그램 창에 보이는 글자와 단추 (UI Automation)."""
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _UIA.replace("PID_HERE", str(pid))],
                          capture_output=True, timeout=90)
    text = done.stdout.decode("utf-8", "replace").strip()
    try:
        return json.loads(text) if text else []
    except ValueError:
        print("UIA:", text[:300], done.stderr.decode("utf-8", "replace")[:300])
        return []


def find_control(pid: int, name: str) -> dict | None:
    return next((c for c in controls(pid) if c["name"] == name), None)


def click_control(pid: int, name: str) -> bool:
    c = find_control(pid, name)
    if c is None:
        return False
    click(c["x"] + c["w"] // 2, c["y"] + c["h"] // 2)
    return True


def describe(pid: int) -> None:
    for w in windows(pid):
        print("   window", w["class"], repr(w["title"]), w["rect"])


def quit_app(pid: int, alive, seconds: float = 20) -> bool:
    """사용자처럼 끈다: 안내 창을 닫고, 도크의 끄기 단추를 누르고, 종료 때 뜨는 창을 닫는다."""
    move(5, 5)
    dock = "싹싹캡처"  # 도크에 닫기를 보내면 끝나지 않고 트레이로 숨는다
    for w in windows(pid):
        if w["title"] and w["title"] != dock:
            close(w["hwnd"])
    time.sleep(0.8)
    if not click_control(pid, "싹싹캡처 끄기"):
        print("   no quit button:", [c["name"] for c in controls(pid)][:40])
        return False

    def gone():
        for w in windows(pid):
            if w["title"] and w["title"] != dock:
                close(w["hwnd"])
        return not alive()

    return bool(wait_for(gone, seconds, 0.5))
