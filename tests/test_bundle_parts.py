"""GPL 전용이거나 쓰지 않는 Qt 부품이 배포 파일에 들어가지 않는지 본다. 빌드하지 않고 build.spec 만 돌린다."""
import importlib.util
import sys
from types import SimpleNamespace

import pytest

from conftest import ROOT

BANNED = [r"PySide6\Qt6VirtualKeyboard.dll", r"PySide6\plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll",
          r"PySide6\Qt6Qml.dll", r"PySide6\Qt6QmlModels.dll", r"PySide6\Qt6Quick.dll", r"PySide6\Qt6Pdf.dll",
          r"PySide6\plugins\imageformats\qpdf.dll", r"PySide6\opengl32sw.dll"]
NEEDED = [r"PySide6\Qt6Core.dll", r"PySide6\Qt6Gui.dll", r"PySide6\Qt6Widgets.dll", r"PySide6\Qt6Svg.dll",
          r"PySide6\plugins\platforms\qwindows.dll", r"bin\ffmpeg.exe"]


def test_spec_drops_unused_qt_parts(monkeypatch):
    entries = [(name.replace("\\", "/"), "src", "BINARY") for name in BANNED + NEEDED]
    built = {}

    def analysis(*args, **kwargs):
        built["a"] = SimpleNamespace(binaries=list(entries), datas=list(entries), pure=[], zipped_data=[],
                                     scripts=[], zipfiles=[])
        return built["a"]

    monkeypatch.setitem(sys.modules, "ffmpeg_guard", SimpleNamespace(verify_ffmpeg=lambda path: None))
    monkeypatch.setattr(sys, "path", list(sys.path))
    code = (ROOT / "build.spec").read_text(encoding="utf-8")
    exec(compile(code, "build.spec", "exec"), {"SPEC": str(ROOT / "build.spec"), "Analysis": analysis,
                                               "PYZ": lambda *a, **k: None, "EXE": lambda *a, **k: None,
                                               "COLLECT": lambda *a, **k: None})
    kept = [name.replace("\\", "/") for name in NEEDED]
    assert [e[0] for e in built["a"].binaries] == kept
    assert [e[0] for e in built["a"].datas] == kept


def test_package_stops_when_a_banned_part_is_in_the_build(tmp_path):
    loader = importlib.util.spec_from_file_location("ssak_package_parts", ROOT / "tools" / "package.py")
    package = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(package)
    folder = tmp_path / "PySide6"
    folder.mkdir()
    (folder / "Qt6Widgets.dll").write_bytes(b"")
    crypto = tmp_path / "_internal" / "cryptography" / "hazmat" / "bindings"
    crypto.mkdir(parents=True)
    (crypto / "_rust.abi3.pyd").write_bytes(b"")
    (tmp_path / "_internal" / "_cffi_backend.cp312-win_amd64.pyd").write_bytes(b"")
    package.check_bundle(tmp_path)
    (folder / "Qt6VirtualKeyboard.dll").write_bytes(b"")
    with pytest.raises(RuntimeError, match="Qt6VirtualKeyboard"):
        package.check_bundle(tmp_path)


def test_installer_removes_the_parts_left_by_older_installs():
    """덮어 설치는 옛 파일을 지우지 않는다. 1.0.8 이 깐 10개를 정확한 경로로만 지워야 한다."""
    left_by_108 = ["Qt6VirtualKeyboard.dll", r"plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll",
                   "Qt6Qml.dll", "Qt6QmlMeta.dll", "Qt6QmlModels.dll", "Qt6QmlWorkerScript.dll", "Qt6Quick.dll",
                   "Qt6Pdf.dll", "opengl32sw.dll", r"plugins\imageformats\qpdf.dll"]
    setup = (ROOT / "tools" / "installer.iss").read_text(encoding="utf-8")
    deletes = setup.split("[InstallDelete]")[1].split("[Icons]")[0]
    under_app = [line for line in deletes.splitlines() if line.startswith("Type:") and "{app}" in line]
    assert sorted(under_app) == sorted(
        f'Type: files; Name: "{{app}}\\_internal\\PySide6\\{name}"' for name in left_by_108)
