"""설치 파일을 조용히 설치하고, 켜고, 끄고, 덮어 설치하고, 지우고, 다시 설치해 본다.

사용법: python install_check.py <Setup.exe>"""
import os
import subprocess
import sys
import time
import winreg
from pathlib import Path

import win

SETUP = Path(sys.argv[1]).resolve()
APP = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "싹싹김치 캡처"
EXE = APP / "싹싹김치 캡처.exe"
KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{B7A4F5E2-9C2D-4B1A-8E3F-1F2A3B4C5D6E}_is1"
LOG = Path(os.environ["USERPROFILE"]) / ".ssakkimchi" / "logs" / "ssakkimchi.log"
failed = []


def check(name, ok, proof=""):
    print(("PASS" if ok else "FAIL"), name, "|", proof)
    if not ok:
        failed.append(name)


def registered():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            return {n: winreg.QueryValueEx(k, n)[0] for n in ("DisplayVersion", "UninstallString", "InstallLocation")}
    except OSError:
        return None


def run_quiet(args, seconds=240):
    start = time.monotonic()
    proc = subprocess.Popen(args)
    try:
        rc = proc.wait(seconds)
    except subprocess.TimeoutExpired:
        for w in win.windows():
            if w["title"]:
                print("   on screen:", w["pid"], w["class"], repr(w["title"]))
                if w["class"] in ("#32770", "TMsgForm", "TWizardForm"):
                    print("     ", [c["name"] for c in win.controls(w["pid"])])
        proc.kill()
        rc = "timeout"
    return rc, time.monotonic() - start


def install(name):
    log = Path(os.environ["RUNNER_TEMP"]) / "setup.log"
    rc, took = run_quiet([str(SETUP), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}"])
    info = registered()
    ok = rc == 0 and EXE.is_file() and info is not None
    check(name, ok, f"rc={rc} {took:.0f}s files={sum(p.is_file() for p in APP.rglob('*')) if APP.is_dir() else 0} {info}")
    if not ok and log.is_file():
        print(log.read_text("utf-8", "replace")[-3000:])
    return ok


def start_and_stop(name):
    seen = LOG.stat().st_size if LOG.is_file() else 0
    before = {w["hwnd"] for w in win.windows()}
    start = time.monotonic()
    proc = subprocess.Popen([str(EXE)], cwd=str(Path.home()))
    shown = win.wait_for(lambda: win.windows(proc.pid), 40)
    check(f"{name}: 창이 뜬다", bool(shown), f"{time.monotonic() - start:.1f}s")
    time.sleep(20)
    win.describe(proc.pid)
    strange = [w for w in win.windows() if w["hwnd"] not in before and w["pid"] != proc.pid and w["title"]]
    dialogs = [w for w in win.windows(proc.pid) if w["class"] == "#32770"]
    check(f"{name}: 20초 동안 켜져 있다", proc.poll() is None and bool(win.windows(proc.pid)) and not dialogs,
          f"rc={proc.poll()} dialogs={dialogs} other={[(w['class'], w['title']) for w in strange]}")
    print("   text:", [c["name"] for c in win.controls(proc.pid)][:60])
    closed = win.quit_app(proc.pid, lambda: proc.poll() is None)
    check(f"{name}: 끄기 단추로 끝난다", closed and proc.returncode == 0, f"rc={proc.poll()}")
    if not closed:
        win.describe(proc.pid)
        proc.kill()
        proc.wait()
    text = LOG.read_bytes()[seen:].decode("utf-8", "replace") if LOG.is_file() else ""
    bad = [line for line in text.splitlines() if "[ERROR]" in line or "[CRITICAL]" in line or "Traceback" in line]
    check(f"{name}: 로그에 오류가 없다", bool(text) and not bad, f"{len(text.splitlines())} lines {bad}")


if install("조용히 설치"):
    start_and_stop("첫 실행")
    start_and_stop("다시 실행")
    install("덮어 설치")
    start_and_stop("덮어 설치 뒤 실행")
    info = registered()
    rc, took = run_quiet([info["UninstallString"].strip('"'), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
    win.wait_for(lambda: not EXE.exists() and registered() is None, 40, 0.5)
    start = time.monotonic()
    # 제거기는 자신을 맨 마지막에, 끝난 뒤에 지운다
    gone = win.wait_for(lambda: not APP.exists(), 60, 0.2)
    # 빈 폴더가 남는 것은 따로 적어만 둔다
    print(f"   설치 폴더가 사라짐: {bool(gone)} {time.monotonic() - start:.1f}s 뒤")
    left = [str(p.relative_to(APP)) for p in APP.rglob("*")][:20] if APP.exists() else []
    check("제거", rc == 0 and not left and registered() is None, f"rc={rc} {took:.0f}s left={left}")
    check("제거해도 내 설정은 남는다", LOG.is_file(), str(LOG.parent.parent.name))
    if install("제거 뒤 다시 설치"):
        start_and_stop("다시 설치한 앱")
print("FAILED:", failed)
sys.exit(bool(failed))
