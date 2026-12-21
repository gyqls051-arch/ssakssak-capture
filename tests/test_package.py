"""--bundle-only가 배포 폴더의 ffmpeg를 다시 확인하고, 다르면 아무것도 만들지 않는지 본다."""
import hashlib
import importlib.util
import os
import subprocess
import sys
import zipfile
from types import SimpleNamespace

import pytest

import ffmpeg_guard as guard
from conftest import ROOT
from ssakkimchi.version import VERSION
from test_ffmpeg_guard import ENCODERS, LGPL, NOTICE

GOOD = b"MZ good"


@pytest.fixture
def package(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("ssak_package", ROOT / "tools" / "package.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.DIST_ROOT = tmp_path
    module.APP_FOLDER = tmp_path / module.APP_FOLDER_NAME
    module.BUNDLED_FFMPEG = module.APP_FOLDER / "_internal" / "bin" / "ffmpeg.exe"
    module.ZIP_PATH = tmp_path / "app.zip"
    module.BUNDLED_FFMPEG.parent.mkdir(parents=True)
    module.BUNDLED_FFMPEG.write_bytes(GOOD)
    manifest = guard.load_manifest()
    manifest["binaries"]["ffmpeg.exe"] = hashlib.sha256(GOOD).hexdigest()
    monkeypatch.setattr(guard, "load_manifest", lambda: manifest)
    module.config = LGPL
    monkeypatch.setattr(guard, "_run", lambda path, *args: {
        "-encoders": ENCODERS, "-L": NOTICE}.get(args[-1], module.config))
    module.iscc = []

    def run(cmd, **_kwargs):
        module.iscc.append(cmd)
        (tmp_path / f"Setup_SsakKimchiCapture_{VERSION}.exe").write_bytes(b"MZ setup")
        return SimpleNamespace(returncode=0, stdout="")

    module.subprocess = SimpleNamespace(run=run, PIPE=-1, STDOUT=-2)
    module._find_iscc = lambda: ROOT / "ISCC.exe"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_REF", f"refs/tags/v{VERSION}")
    monkeypatch.setattr(module.sys, "argv", ["package.py", "--bundle-only"])
    return module


def test_bundle_only_packs_verified_copy(package):
    assert package.main() == 0
    with zipfile.ZipFile(package.ZIP_PATH) as bundle:
        assert bundle.read(f"{package.APP_FOLDER_NAME}/_internal/bin/ffmpeg.exe") == GOOD
    assert len(package.iscc) == 1


@pytest.mark.parametrize("problem", ["tampered", "missing", "gpl"])
def test_bundle_only_stops_before_any_artifact(package, problem):
    if problem == "tampered":
        package.BUNDLED_FFMPEG.write_bytes(b"MZ evil")
    elif problem == "missing":
        package.BUNDLED_FFMPEG.unlink()
    else:
        package.config = LGPL.replace("--enable-version3", "--enable-version3 --enable-gpl")
    assert package.main() == 1
    assert not package.ZIP_PATH.exists() and package.iscc == []
    with pytest.raises(guard.FfmpegError):  # 설치 파일 단계도 따로 막는다.
        package.build_installer()
    assert package.iscc == []


def test_package_logs_korean_under_cp1252_console():
    env = {**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252", "PYTHONDONTWRITEBYTECODE": "1"}
    code = (
        "import importlib.util, pathlib; "
        f"spec = importlib.util.spec_from_file_location('ssak_package', r'{ROOT / 'tools' / 'package.py'}'); "
        "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); "
        "mod.log('ffmpeg 다운로드: 테스트 → 완료 — OK')"
    )
    proc = subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert "ffmpeg 다운로드: 테스트 → 완료 — OK".encode("utf-8") in proc.stdout
