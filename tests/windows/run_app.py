"""앱을 그대로 켜되, 시험이 보낸 키(SendInput)도 단축키로 받게 한다.

pynput 의 GlobalHotKeys 는 다른 프로그램이 만든 키를 무시한다. 러너에는 진짜 키보드가 없어 그 표시만 지운다.
사용법: python run_app.py <main.py>"""
import inspect
import runpy
import sys
from pathlib import Path

from pynput import keyboard

press, release = keyboard.GlobalHotKeys._on_press, keyboard.GlobalHotKeys._on_release
if "--show" in sys.argv:
    print(inspect.getsource(press), inspect.getsource(release))
    sys.exit()


def _on_press(self, key, injected):
    return press(self, key, False)


def _on_release(self, key, injected):
    return release(self, key, False)


keyboard.GlobalHotKeys._on_press, keyboard.GlobalHotKeys._on_release = _on_press, _on_release
main = Path(sys.argv[1]).resolve()
sys.argv = [str(main)]
sys.path.insert(0, str(main.parent))
runpy.run_path(str(main), run_name="__main__")
