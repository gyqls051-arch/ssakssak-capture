"""앱을 켜 두고 진짜 단축키와 마우스로 간판 기능을 써 본 뒤, 나온 파일과 클립보드를 정답과 비교한다.

사용법: python feature_check.py --ffmpeg <ffmpeg.exe> [--dock] -- <앱 실행 명령...>
--dock: 단축키 대신 도크 단추를 누른다(설치판은 시험이 보낸 키를 단축키로 받지 않는다)."""
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import winreg
from ctypes import wintypes
from pathlib import Path

import mss
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageGrab

import win
from stage_code import BITS, COLUMNS, ROWS

HERE = Path(__file__).resolve().parent
cut = sys.argv.index("--")
FFMPEG = sys.argv[sys.argv.index("--ffmpeg") + 1]
COMMAND = sys.argv[cut + 1:]
DOCK = "--dock" in sys.argv[:cut]
TOOLS = {"1": "부분 캡처", "2": "전체 캡처", "3": "창 캡처", "4": "스크롤 캡처", "5": "색 추출", "6": "거리 측정",
         "7": "OCR", "8": "화면 녹화", "9": "GIF 녹화"}
ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv[:cut] else None
WORK = Path(os.environ["RUNNER_TEMP"]) / "기능 검사"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
FONT = "C:/Windows/Fonts/malgun.ttf"
if not Path(FONT).is_file():
    FONT = next((str(p) for p in Path("C:/Windows/Fonts").glob("*") if p.name.lower() in ("gulim.ttc", "batang.ttc")),
                "C:/Windows/Fonts/arial.ttf")
results, app = [], None


# ── 앱 ──────────────────────────────────────────────
class App:
    def __init__(self, name, hotkeys=None, fresh=False, temp=None, home=None):
        if isinstance(app, App):
            app.kill()  # 앞 시험이 도중에 멈췄으면 아직 켜져 있다
        self.home = home or WORK / f"사용자 {name}"
        self.out = self.home / "캡처 결과"
        root = self.home / ".ssakkimchi"
        root.mkdir(parents=True, exist_ok=True)
        if fresh:
            root.rmdir()
        elif home is None:
            (root / "settings.json").write_text(json.dumps({"captures_dir": str(self.out)}, ensure_ascii=False), "utf-8")
            (root / "palette.json").write_text(json.dumps(
                {"palette": [], "settings": {"guide_seen": True, "hotkeys": hotkeys or {}}}, ensure_ascii=False), "utf-8")
        env = {**os.environ, "USERPROFILE": str(self.home)}
        if temp:
            Path(temp).mkdir(parents=True, exist_ok=True)
            env["TEMP"] = env["TMP"] = str(temp)
        self.log = root / "logs" / "ssakkimchi.log"
        self.seen = self.log.stat().st_size if self.log.is_file() else 0
        self.proc = subprocess.Popen(COMMAND, env=env, cwd=str(Path(COMMAND[-1]).parent))
        self.pid = self.proc.pid
        self.buttons, self.stop_at = {}, {}
        if not win.wait_for(lambda: "entering event loop" in self.text(), 60):
            raise RuntimeError(f"app did not start: rc={self.proc.poll()} {self.text()[-800:]}")
        time.sleep(1.5)

    def text(self):
        return self.log.read_bytes()[self.seen:].decode("utf-8", "replace") if self.log.is_file() else ""

    def files(self, pattern="*"):
        return {p for p in self.out.glob(pattern) if not p.name.startswith(".")} if self.out.is_dir() else set()

    def overlays(self):
        sw, sh = screen()
        return [w for w in win.windows(self.pid) if w["rect"][2] - w["rect"][0] >= sw and w["rect"][3] - w["rect"][1] >= sh]

    def click_tool(self, name):
        if name not in self.buttons:
            dock = win.wait_for(lambda: [w for w in win.windows(self.pid) if w["title"] == "싹싹캡처"], 5)
            self.buttons = {c["name"]: (c["x"] + c["w"] // 2, c["y"] + c["h"] // 2) for c in win.controls(self.pid)
                            if dock and c["type"] != "ControlType.Window"}
        win.click(*self.buttons[name])

    def alive(self):
        return self.proc.poll() is None

    def stop(self):
        ok = win.quit_app(self.pid, self.alive)
        if not ok:
            win.describe(self.pid)
            self.kill()
        return ok

    def kill(self):
        if self.alive():
            self.proc.kill()
            self.proc.wait()


def screen():
    return win.user32.GetSystemMetrics(0), win.user32.GetSystemMetrics(1)


class Stage:
    def __init__(self, kind, x, y, w, h, png=None):
        args = [sys.executable, str(HERE / "stage.py"), kind, *map(str, (x, y, w, h))] + ([str(png)] if png else [])
        self.box = (x, y, w, h)
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE)
        if self.proc.stdout.readline().strip() != b"ready":
            raise RuntimeError("stage window failed")
        self.hwnd = next(w["hwnd"] for w in win.windows(self.proc.pid) if w["title"] == "시험 창")
        time.sleep(0.3)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.proc.kill()
        self.proc.wait()


# ── 도우미 ──────────────────────────────────────────
def grab():
    with mss.MSS() as s:
        shot = s.grab(s.monitors[1])
        return np.asarray(Image.frombytes("RGB", shot.size, shot.rgb))


def load(path):
    return np.asarray(Image.open(path).convert("RGB"))


def new_file(before, pattern="*.png", seconds=15):
    def test():
        made = app.files(pattern) - before
        return next(iter(made)) if made else None
    return win.wait_for(test, seconds)


def clipboard_text():
    u, k = win.user32, win.kernel32
    u.GetClipboardData.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    for _ in range(20):
        if u.OpenClipboard(None):
            break
        time.sleep(0.05)
    try:
        h = u.GetClipboardData(13)
        if not h:
            return None
        text = ctypes.wstring_at(k.GlobalLock(h))
        k.GlobalUnlock(h)
        return text
    finally:
        u.CloseClipboard()


def clear_clipboard():
    if win.user32.OpenClipboard(None):
        win.user32.EmptyClipboard()
        win.user32.CloseClipboard()


def clipboard_image():
    for _ in range(10):
        try:
            image = ImageGrab.grabclipboard()
            return None if image is None or isinstance(image, list) else np.asarray(image.convert("RGB"))
        except OSError:
            time.sleep(0.1)
    return None


def clipboard_formats(want):
    """클립보드에 놓인 그림 형식마다 저장한 파일과 색이 얼마나 다른지. 프로그램마다 읽는 형식이 다르다."""
    u, k = win.user32, win.kernel32
    u.GetClipboardData.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = k.GlobalSize.argtypes = [ctypes.c_void_p]
    k.GlobalSize.restype = ctypes.c_size_t
    out = []
    if not u.OpenClipboard(None):
        return out
    try:
        fmt = u.EnumClipboardFormats(0)
        while fmt:
            name = ctypes.create_unicode_buffer(80)
            u.GetClipboardFormatNameW(fmt, name, 80)
            label, note = name.value or {2: "CF_BITMAP", 8: "CF_DIB", 17: "CF_DIBV5"}.get(fmt, str(fmt)), ""
            if fmt in (8, 17) or label in ("PNG", "image/png"):
                h = u.GetClipboardData(fmt)
                if h:
                    data = ctypes.string_at(k.GlobalLock(h), k.GlobalSize(h))
                    k.GlobalUnlock(h)
                    if fmt in (8, 17):
                        size, w, hh = np.frombuffer(data, "<i4", 3)
                        bits, comp = np.frombuffer(data, "<u2", 1, 14)[0], np.frombuffer(data, "<u4", 1, 16)[0]
                        start = int(size) + (12 if comp == 3 and size == 40 else 0)
                        line = (int(w) * int(bits) // 8 + 3) // 4 * 4
                        px = np.frombuffer(data, np.uint8, line * abs(int(hh)), start).reshape(abs(int(hh)), line)
                        px = px[:, :int(w) * int(bits) // 8].reshape(abs(int(hh)), int(w), int(bits) // 8)[:, :, 2::-1]
                        image, note = (px[::-1] if hh > 0 else px), f"{bits}bit comp={comp} "
                    else:
                        image = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))
                    if image.shape == want.shape:
                        d = np.abs(image.astype(int) - want)
                        note += f"다른 픽셀 {int(d.any(axis=2).sum())} 가장 큰 차이 {int(d.max())}"
                    else:
                        note += f"크기 {image.shape}"
            out.append(f"{label}: {note}")
            fmt = u.EnumClipboardFormats(fmt)
    finally:
        u.CloseClipboard()
    return out


def pattern(w, h, seed=1):
    rng = np.random.default_rng(seed)
    small = rng.integers(0, 256, (h // 8 + 1, w // 8 + 1, 3), dtype=np.uint8)
    out = small.repeat(8, 0).repeat(8, 1)[:h, :w].copy()
    out[:h // 4, :w // 4] = (200, 30, 60)
    return out


def save(array, name):
    path = WORK / name
    Image.fromarray(array).save(path)
    return path


def same(a, b):
    if a is None or b is None or a.shape != b.shape:
        return f"크기 {None if a is None else a.shape} / 기대 {None if b is None else b.shape}"
    bad = int(np.count_nonzero((a != b).any(axis=2)))
    return "" if not bad else f"다른 픽셀 {bad}/{a.shape[0] * a.shape[1]}"


def trigger(digit):
    """Alt+숫자, 또는 같은 도크 단추."""
    if DOCK:
        win.wait_for(lambda: [w for w in win.windows(app.pid) if w["title"] == "싹싹캡처"], 10)
        time.sleep(0.4)
        app.click_tool(TOOLS[digit])
    else:
        win.press("alt", digit)


def open_picker(*keys):
    if len(keys) == 2 and keys[0] == "alt":
        trigger(keys[1])
    else:
        win.press(*keys)
    if not win.wait_for(app.overlays, 5):
        raise AssertionError(f"{'+'.join(keys)}: 고르는 화면이 뜨지 않음")
    time.sleep(0.4)


def feature(name):
    def wrap(fn):
        if ONLY and not any(o in fn.__name__ for o in ONLY):
            return fn
        print(f"\n=== {name}")
        start = time.monotonic()
        try:
            ok, proof = fn()
        except Exception as exc:
            traceback.print_exc(limit=3)
            ok, proof = False, f"{type(exc).__name__}: {exc}"
        if ok is not None:
            results.append((name, ok, proof))
        print(f"RESULT | {name} | {'됨' if ok else '확인 못 함' if ok is None else '안 됨'} | {proof} | {time.monotonic() - start:.0f}s")
        if ok is None:
            results.append((name, None, proof))
        for w in win.windows():
            if w["class"] == "CabinetWClass":
                win.close(w["hwnd"])
        if app is not None and app.alive() and app.overlays():
            print("   overlay still up, pressing Esc")
            win.press("esc")
        time.sleep(0.6)
        return fn
    return wrap


# ── 준비 ────────────────────────────────────────────
class DEVMODE(ctypes.Structure):
    _fields_ = [("name", wintypes.WCHAR * 32), ("spec", wintypes.WORD), ("driver", wintypes.WORD), ("size", wintypes.WORD),
                ("extra", wintypes.WORD), ("fields", wintypes.DWORD), ("pos", wintypes.LONG * 2),
                ("orient", wintypes.DWORD), ("fixed", wintypes.DWORD), ("a", ctypes.c_short * 5),
                ("form", wintypes.WCHAR * 32), ("log", wintypes.WORD), ("bits", wintypes.DWORD),
                ("w", wintypes.DWORD), ("h", wintypes.DWORD), ("rest", wintypes.DWORD * 10)]


mode = DEVMODE()
mode.size = ctypes.sizeof(DEVMODE)
win.user32.EnumDisplaySettingsW(None, -1, ctypes.byref(mode))
mode.w, mode.h, mode.fields = 1920, 1080, 0x180000
print("set 1920x1080:", win.user32.ChangeDisplaySettingsW(ctypes.byref(mode), 0), "screen:", screen(), "font:", FONT)
time.sleep(2)
win.user32.SystemParametersInfoW(0x0057, 0, None, 0)
for w in win.windows():
    if w["title"]:
        print("   desktop:", w["class"], repr(w["title"]), w["rect"])
X, Y, W, H = 220, 140, 640, 480
PATTERN = pattern(W, H)
PATTERN_PNG = save(PATTERN, "무늬.png")


@feature("처음 켜기: 안내, 도크, 사진 폴더에 저장")
def first_run():
    global app
    app = App("새 사용자", fresh=True)
    names = [c["name"] for c in win.controls(app.pid)]
    dock = [n for n in ("부분 캡처", "전체 캡처", "창 캡처", "스크롤 캡처", "색 추출", "거리 측정", "OCR", "화면 녹화", "GIF 녹화") if n in names]
    titles = [w["title"] for w in win.windows(app.pid) if w["title"] not in ("", "싹싹캡처")]
    for w in win.windows(app.pid):
        if w["title"] and w["title"] != "싹싹캡처":
            win.close(w["hwnd"])
    time.sleep(0.5)
    trigger("2")
    path = app.home / ".ssakkimchi" / "settings.json"
    folder = win.wait_for(lambda: path.is_file() and json.loads(path.read_text("utf-8")).get("captures_dir"), 10)
    made = win.wait_for(lambda: list(Path(folder).glob("*_full_*.png")), 10) if folder else []
    ok = len(dock) == 9 and bool(titles) and bool(made) and Path(folder).name == "싹싹캡처"
    proof = f"도크 단추 {len(dock)}/9, 안내 창 {titles}, 저장 폴더 …/{'/'.join(Path(folder or '?').parts[-2:])}, 파일 {len(made or [])}개"
    second = subprocess.run(COMMAND, env={**os.environ, "USERPROFILE": str(app.home)}, cwd=str(Path(COMMAND[-1]).parent), timeout=60).returncode
    ended = app.stop()
    return ok and ended and second == 0, f"{proof}, 두 번째 실행은 스스로 끝남 rc={second}, 끄기 {'정상' if ended else '실패'}"


app = App("기본")


@feature("부분 캡처 (Alt+1)")
def region():
    with Stage("pattern", X, Y, W, H, PATTERN_PNG):
        before = app.files()
        clear_clipboard()
        open_picker("alt", "1")
        win.drag(X + 40, Y + 30, X + 440, Y + 330)
        path = new_file(before)
        time.sleep(0.3)
        want = PATTERN[30:331, 40:441]
        got = load(path) if path else None
        a, b = same(got, want), same(clipboard_image(), want)
        # 끌기를 거꾸로 해도 같은 영역
        before = app.files()
        open_picker("alt", "1")
        win.drag(X + 440, Y + 330, X + 40, Y + 30)
        c = same(load(new_file(before)), want)
        # Esc와 우클릭은 저장 없이 닫는다
        before = app.files()
        open_picker("alt", "1")
        win.press("esc")
        gone = win.wait_for(lambda: not app.overlays(), 3)
        time.sleep(0.5)
        d = "" if gone and app.files() == before else "Esc로 취소되지 않음"
    return not (a or b or c or d), f"{path and path.name} {None if got is None else got.shape[1::-1]} 파일:{a or '픽셀 같음'} 클립보드:{b or '픽셀 같음'} 거꾸로:{c or '같음'} Esc:{d or '취소됨'}"


@feature("도크 단추로 부분 캡처")
def dock_click():
    with Stage("pattern", X, Y, W, H, PATTERN_PNG):
        before = app.files()
        if not win.click_control(app.pid, "부분 캡처"):
            return False, "도크에서 단추를 찾지 못함"
        if not win.wait_for(app.overlays, 5):
            return False, "고르는 화면이 뜨지 않음"
        time.sleep(0.4)
        win.drag(X, Y, X + 99, Y + 79)
        got = load(new_file(before))
        bad = same(got, PATTERN[:80, :100])
    return not bad, f"{got.shape[1::-1]} {bad or '픽셀 같음'}"


@feature("도크 단추를 누르고 Esc로 취소한 뒤 마우스를 옮기지 않고 다시 누르기")
def dock_again():
    app.click_tool("부분 캡처")
    first = bool(win.wait_for(app.overlays, 5))
    time.sleep(0.4)
    win.press("esc")
    win.wait_for(lambda: not app.overlays(), 3)
    time.sleep(2)
    spot = win.cursor()
    win.button(2)
    time.sleep(0.06)
    win.button(4)
    again = bool(win.wait_for(app.overlays, 3))
    moved = None
    if not again:
        win.move(spot[0] + 4, spot[1] + 4)
        time.sleep(0.2)
        win.click(*spot)
        moved = bool(win.wait_for(app.overlays, 3))
    win.press("esc")
    return first and again, f"처음 {first}, 같은 자리에서 다시 {again}, 조금 움직인 뒤 {moved}"


@feature("전체 캡처 (Alt+2)")
def full():
    with Stage("pattern", X, Y, W, H, PATTERN_PNG):
        before = app.files()
        clear_clipboard()
        trigger("2")
        path = new_file(before)
        time.sleep(0.3)
        got = load(path)
        a = same(got[Y:Y + H, X:X + W], PATTERN)
        size = got.shape[1::-1] == screen()
        clip = clipboard_image()
        print("   clipboard:", clipboard_formats(got))
        b = same(clip, got)
        alpha = np.asarray(Image.open(path).convert("RGBA"))[:, :, 3]
        print("   PNG mode", Image.open(path).mode, "alpha:", dict(zip(*(v.tolist() for v in np.unique(alpha, return_counts=True)))),
              "sample file/clip", got[1000, 1500], None if clip is None else clip[1000, 1500])
        if clip is not None and clip.shape == got.shape:
            d = np.abs(clip.astype(int) - got)
            print("   same when moved 3 pixels:", round(float((clip[:, 3:] == got[:, :-3]).all(axis=2).mean()), 4),
                  round(float((clip[:, :-3] == got[:, 3:]).all(axis=2).mean()), 4))
            print("   difference: max", int(d.max()), "mean", round(float(d.mean()), 3), "where",
                  [int(v) for v in np.argwhere(d.any(axis=2)).min(axis=0)] if d.any() else None)
        b = b or ("" if alpha.min() == 255 else f"투명한 픽셀 {int((alpha < 255).sum())}")
    return size and not a and not b, f"{got.shape[1::-1]} (화면 {screen()}) 시험 창 {a or '픽셀 같음'} 클립보드:{b or '같음'}"


@feature("창 캡처 (Alt+3)")
def window():
    with Stage("titled", X, Y, W, H, PATTERN_PNG) as stage:
        l, t, r, b = win.rect_of(stage.hwnd)
        p = wintypes.POINT(0, 0)
        win.user32.ClientToScreen(wintypes.HWND(stage.hwnd), ctypes.byref(p))
        before = app.files()
        open_picker("alt", "3")
        win.move((l + r) // 2, (t + b) // 2)
        time.sleep(0.5)
        win.click((l + r) // 2, (t + b) // 2)
        got = load(new_file(before))
        time.sleep(0.3)
        clip = same(clipboard_image(), got)
        size = got.shape[1::-1] == (r - l, b - t)
        cx, cy = p.x - l, p.y - t
        # 창 모서리가 둥글어 아래쪽 줄은 비교에서 뺀다
        inside = same(got[cy:cy + H - 12, cx + 2:cx + W - 2], PATTERN[:H - 12, 2:W - 2])
        before = app.files()
        open_picker("alt", "3")
        win.press("esc")
        esc = bool(win.wait_for(lambda: not app.overlays(), 3)) and app.files() == before
    return size and not inside and not clip and esc, f"클립보드 {clip or '같음'} {got.shape[1::-1]} / 창 {(r - l, b - t)} 내용 {inside or '픽셀 같음'} Esc 취소 {esc}"


def page_image(width, height, sparse=False):
    """줄마다 다른 글이 있는 긴 문서."""
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 18)
    rng = np.random.default_rng(7)
    words = "싹싹캡처 문서 화면 스크롤 확인 사과 바다 나무 page line sample 여름 겨울 1234 노트 정리".split()
    if sparse:
        y = 40
        while y < height - 30:
            d.text((60, y), f"{y}번째 {words[int(rng.integers(len(words)))]}", font=font, fill="#222")
            y += int(rng.integers(100, 200))
        return np.asarray(img)
    for n, y in enumerate(range(10, height - 30, 32)):
        text = " ".join(words[i] for i in rng.integers(0, len(words), 7))
        d.text((24, y), f"{n:03d} {text}", font=font, fill=tuple(int(v) for v in rng.integers(0, 120, 3)))
        if n % 9 == 4:
            d.rectangle((width - 160, y, width - 40, y + 70), fill=tuple(int(v) for v in rng.integers(60, 255, 3)))
    return np.asarray(img)


def where(view, page):
    """지금 보이는 부분이 문서의 몇 번째 줄부터인지. 못 찾으면 -1."""
    for top in range(page.shape[0] - view.shape[0] + 1):
        if np.array_equal(view[::60], page[top:top + view.shape[0]:60]) and np.array_equal(view, page[top:top + view.shape[0]]):
            return top
    return -1


def runs(got, page):
    """받은 그림이 문서의 어느 줄들로 이루어졌는지 (문서 줄 시작, 줄 수)."""
    at = {}
    for i, row in enumerate(page):
        at.setdefault(row.tobytes(), []).append(i)
    out, last = [], -2
    for row in got:
        places = at.get(row.tobytes(), [-1])
        here = last + 1 if last + 1 in places else places[0]
        if out and here == last + 1:
            out[-1][1] += 1
        else:
            out.append([here, 1])
        last = here
    return out


def scroll_and_capture(x, y, w, h, notches, pause, step=1, page=None):
    before = app.files()
    open_picker("alt", "4")
    win.drag(x, y, x + w - 1, y + h - 1)
    if not win.wait_for(lambda: not app.overlays(), 3):
        raise AssertionError("영역을 고른 뒤 화면이 닫히지 않음")
    time.sleep(1.0)
    win.move(x + w // 2, y + h // 2)
    tops = []
    for n in range(notches):
        win.wheel(-step)
        time.sleep(pause)
        if page is not None and n % 6 == 0:
            tops.append(where(grab()[y:y + h, x:x + w], page))
    if page is not None:
        print("   실제로 굴러간 위치:", tops)
    path = new_file(before, "*_scroll_*.png", 60)
    if path is None:
        raise AssertionError("결과 파일이 없음 (취소되었거나 이어 붙이지 못함)")
    time.sleep(0.3)
    print("   클립보드와 파일:", same(clipboard_image(), load(path)) or "같음")
    return load(path), path


def compare_page(got, page):
    """받은 그림이 문서 전체와 같은지, 아니면 어디가 다른지."""
    if got.shape == page.shape:
        diff = (np.abs(got.astype(int) - page) > 2).any(axis=2)
        rows = np.flatnonzero(diff.any(axis=1))
        if not rows.size:
            return True, f"{got.shape[1::-1]} 문서와 픽셀 같음"
        return False, f"{got.shape[1::-1]} 다른 줄 {rows.size}개 ({rows[0]}~{rows[-1]})"
    orange = int((got == (255, 140, 0)).all(axis=(1, 2)).sum())
    return False, f"{got.shape[1::-1]} / 문서 {page.shape[1::-1]}, 표시선 {orange}줄, 문서의 줄 (시작, 수) {runs(got, page)[:12]}"


@feature("스크롤 캡처: 글이 빽빽한 문서 (Alt+4)")
def scroll_dense():
    page = page_image(700, 3600)
    with Stage("page", X, Y, 700, 560, save(page, "긴 문서.png")):
        got, path = scroll_and_capture(X, Y, 700, 560, 56, 0.22, page=page)
        return compare_page(got, page)


@feature("스크롤 캡처: 거의 빈 넓은 문서")
def scroll_sparse():
    page = page_image(1100, 2600, sparse=True)
    with Stage("page", X, Y, 1100, 700, save(page, "빈 문서.png")):
        got, path = scroll_and_capture(X, Y, 1100, 700, 36, 0.22, page=page)
        return compare_page(got, page)


def edge(page, sticky):
    """진짜 브라우저(Edge)에서 부드럽게 굴러가는 웹페이지."""
    exe = next((p for p in (Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe",
                            Path(os.environ["ProgramFiles"]) / "Microsoft/Edge/Application/msedge.exe") if p.is_file()), None)
    if exe is None:
        return None
    save(page, "web.png")
    head = ("<div style='position:fixed;top:0;left:0;width:100%;height:50px;background:#113355;color:#fff;"
            "font:20px sans-serif;line-height:50px'>&nbsp;고정 머리글 MENU</div>" if sticky else "")
    html = WORK / "긴 웹페이지.html"
    html.write_text(f"<!doctype html><meta charset=utf-8><title>시험 웹페이지</title><style>body{{margin:0}}"
                    f"::-webkit-scrollbar{{display:none}}img{{display:block}}</style>{head}<img src=web.png>", "utf-8")
    proc = subprocess.Popen([str(exe), f"--app={html.as_uri()}", f"--user-data-dir={WORK / 'edge'}", "--no-first-run",
                             "--window-position=200,60", "--window-size=760,760", "--force-device-scale-factor=1",
                             "--force-color-profile=srgb", "--disable-features=msEdgeSidebarV2"])
    top = win.wait_for(lambda: next((w for w in win.windows() if w["title"] == "시험 웹페이지"), None), 30)
    if top is None:
        proc.kill()
        return None
    time.sleep(3)
    win.user32.SetWindowPos(wintypes.HWND(top["hwnd"]), wintypes.HWND(-1), 0, 0, 0, 0, 3)
    time.sleep(0.5)
    return proc, top


def web_scroll(sticky):
    page = page_image(700, 4200)
    opened = edge(page, sticky)
    if opened is None:
        return None, "Edge를 띄우지 못함"
    proc, top = opened
    try:
        shot = grab()
        # 화면에서 문서가 놓인 자리를 찾는다: 문서의 첫(머리글 아래) 줄들과 똑같은 곳
        first = 50 if sticky else 0
        need = page[first:first + 200]
        found = None
        l, t, r, b = top["rect"]
        for y in range(t, b - 260):
            for x in range(l, l + 20):
                if np.array_equal(shot[y:y + 200:40, x:x + 700], need[::40]) and np.array_equal(shot[y:y + 200, x:x + 700], need):
                    found = (x, y - first)
                    break
            if found:
                break
        if found is None:
            return None, f"Edge 창에서 문서를 찾지 못함 {top['rect']}"
        x, y = found
        h = b - y - 12
        got, path = scroll_and_capture(x, y, 700, h, 40, 0.35)
        want = page.copy()
        if sticky:
            want[:50] = shot[y:y + 50, x:x + 700]
        # 고른 영역의 아래 끝이 창 끝보다 조금 위라 문서의 마지막 몇 줄은 영역에 들어오지 않는다
        return compare_page(got, want[:got.shape[0]] if 0 <= want.shape[0] - got.shape[0] <= 13 else want)
    finally:
        win.close(top["hwnd"])
        time.sleep(1)
        proc.kill()


@feature("스크롤 캡처: Edge 웹페이지")
def scroll_edge():
    return web_scroll(False)


@feature("스크롤 캡처: 고정 머리글이 있는 Edge 웹페이지")
def scroll_edge_sticky():
    return web_scroll(True)


@feature("색 추출 (Alt+5)")
def color():
    with Stage("pattern", X, Y, W, H, PATTERN_PNG):
        clear_clipboard()
        open_picker("alt", "5")
        out = []
        for px, py in ((20, 20), (333, 222), (600, 401)):
            win.move(X + px, Y + py)
            time.sleep(0.25)
            win.click(X + px, Y + py)
            want = "#%02X%02X%02X" % tuple(PATTERN[py, px])
            win.wait_for(lambda: clipboard_text() == want, 2)
            out.append((clipboard_text(), want))
        win.press("esc")
        gone = win.wait_for(lambda: not app.overlays(), 3)
    data = json.loads((app.home / ".ssakkimchi" / "palette.json").read_text("utf-8"))["palette"]
    ok = all(a == b for a, b in out) and bool(gone) and data[:3] == [b for _, b in reversed(out)]
    return ok, f"(복사된 값, 실제 색) {out} 팔레트 {data[:3]} Esc {bool(gone)}"


@feature("거리 측정 (Alt+6)")
def distance():
    clear_clipboard()
    open_picker("alt", "6")
    win.click(300, 200)
    time.sleep(0.2)
    win.click(600, 600)
    text = win.wait_for(clipboard_text, 3)
    open_picker("alt", "6")
    win.press("esc")
    gone = bool(win.wait_for(lambda: not app.overlays(), 3))
    return text == "500 px (300 × 400)" and gone, f"{text!r} (정답 500 px, 300 × 400) Esc {gone}"


def ocr_languages():
    from winsdk.windows.media.ocr import OcrEngine
    engine = OcrEngine.try_create_from_user_profile_languages()
    return [l.language_tag for l in OcrEngine.available_recognizer_languages], engine and engine.recognizer_language.language_tag


def ocr_run(lines, size=(760, 300), px=28):
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((24, 20 + i * (px + 20)), line, font=ImageFont.truetype(FONT, px), fill="black")
    clear_clipboard()
    with Stage("pattern", X, Y, *size, save(np.asarray(img), "글자.png")):
        open_picker("alt", "7")
        win.drag(X, Y, X + size[0] - 1, Y + size[1] - 1)
        text = win.wait_for(clipboard_text, 20)
        shown = win.wait_for(lambda: next((w for w in win.windows(app.pid) if w["title"].startswith("OCR 결과")), None), 3)
        if shown:
            win.close(shown["hwnd"])
    return text or "", bool(shown)


@feature("글자 추출: 영어 (Alt+7)")
def ocr_english():
    langs, used = ocr_languages()
    print("   OCR languages:", langs, "used:", used)
    if used is None:
        return None, f"이 Windows에 글자 인식 언어가 없음 {langs}"
    lines = ["Capture the screen 2026", "Hello Windows OCR", "Save folder and hotkey"]
    text, shown = ocr_run(lines)
    flat = " ".join(text.split())
    return flat == " ".join(lines) and shown, f"언어 {used}, 읽은 글자 {flat!r}, 결과 창 {shown}"


@feature("글자 추출: 한국어")
def ocr_korean():
    langs, used = ocr_languages()
    if not (used or "").startswith("ko"):
        return None, f"한국어 인식 언어가 없음 (있는 언어 {langs}, 쓰는 언어 {used})"
    lines = ["화면을 캡처합니다", "저장 폴더와 단축키"]
    text, shown = ocr_run(lines)
    return "".join(text.split()) == "".join("".join(lines).split()) and shown, f"읽은 글자 {text!r}"


# ── 녹화 ────────────────────────────────────────────
def read_codes(frames):
    """장면마다 찍힌 시각(밀리초)."""
    n, h, w = frames.shape
    out = np.zeros(n, dtype=int)
    for i in range(BITS):
        cx, cy = (i % COLUMNS * 2 + 1) * w // (2 * COLUMNS), (i // COLUMNS * 2 + 1) * h // (2 * ROWS)
        out |= (frames[:, cy - 2:cy + 3, cx - 2:cx + 3].mean(axis=(1, 2)) > 128).astype(int) << i
    return out


def video(path, box=None):
    info = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True).stderr.decode("utf-8", "replace")
    line = next((x.strip() for x in info.splitlines() if "Video:" in x), "")
    size = tuple(map(int, re.search(r"(\d{2,5})x(\d{2,5})", line).groups()))
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info).groups()
    seconds = int(h) * 3600 + int(m) * 60 + float(s)
    crop = "crop=%d:%d:%d:%d," % (box[2], box[3], box[0], box[1]) if box else ""
    w, hh = (box[2], box[3]) if box else size
    done = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-vf", f"{crop}format=gray", "-fps_mode", "passthrough",
                           "-f", "rawvideo", "-"], capture_output=True)
    frames = np.frombuffer(done.stdout, np.uint8).reshape(-1, hh, w)
    return size, seconds, read_codes(frames), line, done.stderr.decode("utf-8", "replace").strip()


def since(code, moment):
    """code가 moment(초)보다 얼마나 뒤인지(초)."""
    span = 1 << BITS
    d = (int(code) - int(moment * 1000)) % span
    return (d - span if d > span // 2 else d) / 1000


def record(keys, area, seconds, pattern_, wait=60):
    x, y, w, h = area
    before = app.files(pattern_)
    open_picker("alt", keys)
    win.drag(x, y, x + w - 1, y + h - 1)
    begun = time.time()
    win.move(5, 500)
    if DOCK and area not in app.stop_at:
        pill = win.wait_for(lambda: win.find_control(app.pid, "녹화 정지"), 15)
        app.stop_at[area] = (pill["x"] + pill["w"] // 2, pill["y"] + pill["h"] // 2)
    time.sleep(max(0.0, begun + seconds - time.time()))
    stopped = time.time()
    if DOCK:
        win.click(*app.stop_at[area])
    else:
        win.press("alt", keys)
    path = new_file(before, pattern_, wait)
    if path is None:
        text = [line for line in app.text().splitlines() if "WARNING" in line or "ERROR" in line or "encoder" in line][-8:]
        raise AssertionError(f"결과 파일이 없음 {text}")
    time.sleep(1)
    return path, begun, stopped


def judge(size, want_size, length, codes, begun, stopped, line, err, late=1.0, frames_per_s=20):
    head, tail = since(codes[0], begun), since(codes[-1], stopped)
    span = since(codes[-1], begun) - head
    steps = [since(b, 0) - since(a, 0) for a, b in zip(codes, codes[1:])]
    distinct = len(set(codes.tolist()))
    ok = (size == want_size and head <= late and tail >= -0.5 and abs(length - span) <= 0.35
          and all(s >= 0 for s in steps) and distinct >= frames_per_s * span and not err)
    return ok, (f"{size[0]}x{size[1]}, 길이 {length:.2f}초 (담긴 실제 시간 {span:.2f}초), 고른 뒤 {head:.2f}초부터, 정지 {-tail:.2f}초 전까지, "
                f"장면 {len(codes)} (서로 다른 {distinct}), 가장 긴 멈춤 {max(steps, default=0):.2f}초, "
                f"{line.split('Video: ')[-1].split(' ')[0]} {err[:120]}")


def mp4(seconds, area=(X, Y, 480, 320), stage=(X, Y, 480, 320), **kw):
    with Stage("moving", *stage):
        path, begun, stopped = record("8", area, seconds, "*.mp4")
        box = None if area == stage else (stage[0] - area[0], stage[1] - area[1], stage[2], stage[3])
        size, length, codes, line, err = video(path, box)
        want = (area[2] - area[2] % 2, area[3] - area[3] % 2)
        ok, proof = judge(size, want, length, codes, begun, stopped, line, err, **kw)
        more = len(app.files("*.mp4"))
        return ok, f"{path.name}: {proof}, 폴더의 영상 {more}개"


@feature("녹화 MP4: 처음 켜고 첫 녹화 8초 (Alt+8)")
def mp4_first():
    return mp4(8)


@feature("녹화 MP4: 두 번째 녹화 5초")
def mp4_second():
    return mp4(5)


@feature("녹화 MP4: 짧은 2초")
def mp4_short():
    return mp4(2)


@feature("녹화 MP4: 홀수 크기 영역")
def mp4_odd():
    return mp4(4, area=(X - 20, Y - 20, 601, 401))


@feature("녹화 MP4: 전체 화면 6초")
def mp4_screen():
    return mp4(6, area=(0, 0, *screen()), frames_per_s=10)


@feature("녹화 GIF: 900x600 6초 (Alt+9)")
def gif():
    area = (X, Y, 900, 600)
    with Stage("moving", *area):
        path, begun, stopped = record("9", area, 6, "*.gif", 90)
    img = Image.open(path)
    frames, length = [], 0
    for i in range(img.n_frames):
        img.seek(i)
        length += img.info["duration"] / 1000
        frames.append(np.asarray(img.convert("L")))
    codes = read_codes(np.stack(frames))
    left = [p.name for p in app.files("*.mp4") if "gif" in p.name]
    ok, proof = judge(img.size, (720, 480), length, codes, begun, stopped, "Video: gif", "", frames_per_s=9)
    return ok and "loop" in img.info, f"{proof}, 반복 {img.info.get('loop')}, 남은 원본 {left}"


@feature("녹화 중 앱이 꺼진 뒤 되살리기")
def crash():
    global app
    with Stage("moving", X, Y, 480, 320):
        before = app.files("*.mp4")
        open_picker("alt", "8")
        win.drag(X, Y, X + 479, Y + 319)
        time.sleep(7)
        app.kill()
    app = App("기본", home=app.home)
    path = new_file(before, "*.mp4", 40)
    if path is None:
        return False, "되살아난 영상이 없음"
    time.sleep(1)
    size, length, codes, line, err = video(path)
    ok = size == (480, 320) and length >= 4 and not err and "record_recovered" in path.name
    return ok, f"{path.name} {size} {length:.2f}초 장면 {len(codes)} {err[:100]}"


# ── 단축키 ──────────────────────────────────────────
@feature("설정 창이 열려 있을 때 단축키")
def modal():
    if DOCK:
        return None, "설치판에는 러너가 진짜 키를 보낼 수 없음"
    if not win.click_control(app.pid, "설정"):
        return False, "설정 단추를 찾지 못함"
    dlg = win.wait_for(lambda: next((w for w in win.windows(app.pid) if w["title"] not in ("", "싹싹캡처")), None), 5)
    if not dlg:
        return False, "설정 창이 뜨지 않음"
    time.sleep(0.5)
    before = app.files()
    win.press("alt", "1")
    covered = bool(win.wait_for(app.overlays, 2))
    captured = None
    if covered:
        time.sleep(0.3)
        win.drag(X, Y, X + 100, Y + 100)
        captured = bool(new_file(before, seconds=3))
        win.press("esc")
        time.sleep(0.5)
    stuck = bool(app.overlays())
    win.close(dlg["hwnd"])
    time.sleep(0.8)
    after = bool(app.overlays())
    win.press("esc")
    return not covered or bool(captured), f"고르는 화면 뜸 {covered}, 뜬 화면에서 캡처됨 {captured}, Esc 뒤 남음 {stuck}, 설정을 닫은 뒤 남음 {after}"


@feature("Alt를 누른 채 보안 화면에 다녀온 뒤 1만 눌렀을 때")
def stuck_alt():
    if DOCK:
        return None, "설치판에는 러너가 진짜 키를 보낼 수 없음"
    u = win.user32
    for f in (u.CreateDesktopW, u.OpenInputDesktop, u.GetThreadDesktop):
        f.restype = wintypes.HANDLE
    old = u.OpenInputDesktop(0, False, 0x10000000)
    new = u.CreateDesktopW("ssak-check", None, None, 0, 0x10000000, None)
    if not old or not new:
        return None, "다른 데스크톱을 만들지 못함"
    win.key("alt", True)
    time.sleep(0.2)
    moved = u.SwitchDesktop(wintypes.HANDLE(new))
    time.sleep(0.5)
    import threading

    def release():
        u.SetThreadDesktop(wintypes.HANDLE(new))
        win.key("alt", False)
    t = threading.Thread(target=release)
    t.start()
    t.join()
    time.sleep(0.3)
    u.SwitchDesktop(wintypes.HANDLE(old))
    time.sleep(0.8)
    held = bool(u.GetAsyncKeyState(0x12) & 0x8000)
    win.press("1")
    opened = bool(win.wait_for(app.overlays, 2))
    win.press("esc")
    time.sleep(0.3)
    win.press("alt")
    if not moved or held:
        return None, f"상황을 만들지 못함 (전환 {moved}, Alt 눌림 {held})"
    return not opened, f"1만 눌렀을 때 캡처가 {'시작됨' if opened else '시작되지 않음'}"


@feature("앱 끄기")
def quit_():
    text = app.text()
    bad = [line for line in text.splitlines() if "[ERROR]" in line or "Traceback" in line]
    ended = app.stop()
    return ended and app.proc.returncode == 0 and not bad, f"rc={app.proc.poll()}, 로그 오류 {bad[:5]}"


@feature("바꾼 단축키와 PrtSc")
def custom_keys():
    global app
    if DOCK:
        return None, "설치판에는 러너가 진짜 키를 보낼 수 없음"
    path = r"Control Panel\Keyboard"

    def route():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                return winreg.QueryValueEx(k, "PrintScreenKeyForSnippingEnabled")[0]
        except OSError:
            return None
    original = route()
    app = App("단축키", hotkeys={"region": "<ctrl>+<shift>+q", "full": "<print_screen>"})
    during = route()
    with Stage("pattern", X, Y, W, H, PATTERN_PNG):
        before = app.files()
        win.press("alt", "1")
        old_key = bool(win.wait_for(app.overlays, 1.5))
        open_picker("ctrl", "shift", "q")
        win.drag(X, Y, X + 99, Y + 99)
        a = same(load(new_file(before)), PATTERN[:100, :100])
        open_picker("ctrl", "shift", "q")
        win.press("esc")
        esc = bool(win.wait_for(lambda: not app.overlays(), 3))
        if not esc:
            print("   foreground:", [w for w in win.windows() if w["hwnd"] == win.user32.GetForegroundWindow()])
            win.move(X, Y)
            win.button(8)
            win.button(16)
            print("   right click closes it:", bool(win.wait_for(lambda: not app.overlays(), 3)))
        before = app.files()
        win.press("print")
        b = new_file(before, "*_full_*.png", 6)
    ended = app.stop()
    restored = route()
    ok = not old_key and esc and not a and b and during == 0 and restored == original and ended
    return bool(ok), (f"Ctrl+Shift+Q 캡처 {a or '픽셀 같음'}, Esc 취소 {esc}, 예전 Alt+1 {'아직 작동' if old_key else '멈춤'}, PrtSc 전체 캡처 {'됨' if b else '안 됨'}, "
                      f"Windows PrtSc 값 {original}→{during}→{restored}")


@feature("한글 임시 폴더에서 녹화와 GIF")
def korean_temp():
    global app
    app = App("한글 이름", temp=WORK / "임시 폴더")
    a, one = mp4(5)
    with Stage("moving", X, Y, 480, 320):
        path, begun, stopped = record("9", (X, Y, 480, 320), 4, "*.gif", 60)
    img = Image.open(path)
    ended = app.stop()
    return a and img.size == (480, 320) and img.n_frames >= 30 and ended, f"MP4 {one} / GIF {img.size} {img.n_frames}장"


print("\n================ SUMMARY")
for name, ok, proof in results:
    print("SUM |", name, "|", "됨" if ok else "확인 못 함" if ok is None else "안 됨", "|", proof)
if app is not None:
    app.kill()
sys.exit(any(ok is False for _, ok, _ in results))
