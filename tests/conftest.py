import os
import sys
import tempfile
from pathlib import Path

# 실제 화면·사용자 설정 폴더를 건드리지 않는다. PySide6보다 먼저 정해야 한다.
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
_home = tempfile.TemporaryDirectory(prefix="ssak-capture-test-", ignore_cleanup_errors=True)
os.environ["USERPROFILE"] = os.environ["HOME"] = _home.name
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import pytest

from ssakkimchi import system_integration

# 실제 PC의 PrtSc 설정(HKCU)을 읽거나 쓰지 않는다. app.py가 이름을 가져가기 전에 바꿔야
# 시험이 끝난 뒤 atexit 복원까지 가짜 값에만 닿는다.
PRTSC = {"value": None, "fail": False}


def _write_prtsc(value):
    if PRTSC["fail"]:
        return False
    PRTSC["value"] = value
    return True


system_integration.read_snipping_route_raw = lambda: PRTSC["value"]
system_integration.get_prtsc_routes_to_snipping = lambda: PRTSC["value"] != 0
system_integration.disable_snipping_route = lambda: _write_prtsc(0)
system_integration.enable_snipping_route = lambda: _write_prtsc(1)
system_integration.restore_snipping_route = _write_prtsc



@pytest.fixture(autouse=True)
def _isolated_pictures(monkeypatch):
    """시험이 실제 사용자의 사진 폴더에 '싹싹캡처'를 만들지 않게 한다.
    사진 폴더가 필요한 시험은 paths.pictures_dir 를 직접 바꿔 끼운다."""
    from ssakkimchi import paths
    monkeypatch.setattr(paths, "pictures_dir", lambda: None)


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="session", autouse=True)
def _one_app(qapp):
    """QCoreApplication만 먼저 만들어져 위젯 테스트가 죽는 일을 막는다."""
