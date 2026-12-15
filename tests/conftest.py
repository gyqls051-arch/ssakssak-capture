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


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="session", autouse=True)
def _one_app(qapp):
    """QCoreApplication만 먼저 만들어져 위젯 테스트가 죽는 일을 막는다."""
