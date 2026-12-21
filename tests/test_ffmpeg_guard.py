import hashlib
import io
import json
import zipfile

import pytest

import ffmpeg_guard as guard
from conftest import ROOT

ENCODERS = " V....D libopenh264          OpenH264\n V....D h264_mf              MF\n"
LGPL = "ffmpeg version n9.1\nconfiguration: --enable-version3 --enable-libopenh264 --disable-libx264 --disable-libx265\n"
NOTICE = ("GNU Lesser General Public License as published by\nthe Free Software Foundation; either version 3 of the License, or\n"
          "(at your option) any later version.\n")


def test_lgpl_build_with_disabled_x264_text_is_accepted():
    guard.check_license_text(LGPL, ENCODERS)


@pytest.mark.parametrize("flag", ["--enable-gpl", "--enable-nonfree", "--enable-libx264", "--enable-libx265"])
def test_forbidden_configuration_stops(flag):
    with pytest.raises(guard.FfmpegError, match=flag):
        guard.check_license_text(LGPL.replace("--enable-version3", "--enable-version3 " + flag), ENCODERS)


@pytest.mark.parametrize("name", ["libx264", "libx264rgb", "libx265"])
def test_forbidden_encoder_stops(name):
    with pytest.raises(guard.FfmpegError, match=name):
        guard.check_license_text(LGPL, ENCODERS + f" V....D {name}   H.264\n")


@pytest.mark.parametrize("text", ["", "ffmpeg version n9.1\n", "configuration:   \n"])
def test_unreadable_configuration_stops(text):
    with pytest.raises(guard.FfmpegError):
        guard.check_license_text(text, ENCODERS)


def test_build_without_version3_stops():
    with pytest.raises(guard.FfmpegError, match="version3"):
        guard.check_license_text(LGPL.replace("--enable-version3 ", ""), ENCODERS)


@pytest.mark.parametrize("text", ["", NOTICE.replace("Lesser ", ""), NOTICE.replace("version 3", "version 2.1")])
def test_license_notice_must_be_lgpl3_or_later(text):
    guard.check_license_notice(NOTICE)
    with pytest.raises(guard.FfmpegError):
        guard.check_license_notice(text)


def test_repository_manifest_is_pinned():
    data = guard.load_manifest()
    assert data["license"] == "LGPL-3.0-or-later"
    notice = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    ffmpeg_notice = notice.split("## 9. FFmpeg")[1].split("\n## ")[0]
    assert "**LGPL-3.0-or-later**" in ffmpeg_notice and "LGPL-3.0-only" not in ffmpeg_notice
    for value in (data["ffmpegVersion"], data["releaseTag"], data["assetName"], data["zipSha256"],
                  data["binaries"]["ffmpeg.exe"], data["ffmpegSourceUrl"]):
        assert value in notice
    text = (ROOT / "licenses" / "LGPL-3.0.txt").read_bytes()
    assert hashlib.sha256(text).hexdigest() == data["binaries"]["LICENSE.txt"]


@pytest.mark.parametrize("key,value", [("releaseTag", "latest"), ("zipSha256", ""),
                                       ("license", "LGPL-3.0-only"), ("license", "GPL-3.0-or-later"),
                                       ("assetName", "ffmpeg-win64-gpl.zip"),
                                       ("downloadUrl", "https://example.com/ffmpeg.zip")])
def test_unpinned_manifest_stops(tmp_path, key, value):
    data = guard.load_manifest()
    data[key] = value
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(guard.FfmpegError):
        guard.load_manifest(path)


@pytest.mark.parametrize("repository,tag,accepted", [
    ("FFmpeg-Builds/FFmpeg-Builds", "autobuild-2026-12-15-12-47", True),
    ("gyqls051-arch/ssakssak-downloader", "ffmpeg-mirror-n9.1-20261215", True),
    ("other/ssakssak-downloader", "ffmpeg-mirror-n9.1-20261215", False),
    ("gyqls051-arch/ssakssak-downloader", "ffmpeg-mirror-n9.1-20261216", False),
    ("gyqls051-arch/ssakssak-downloader", "autobuild-2026-12-15-12-47", False),
])
def test_release_source_is_approved_even_when_url_is_consistent(tmp_path, repository, tag, accepted):
    data = guard.load_manifest()
    asset = data["assetName"]
    url = f"https://github.com/{repository}/releases/download/{tag}/{asset}"
    data.update(repository=repository, releaseTag=tag, downloadUrl=url)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    if accepted:
        assert guard.load_manifest(path) == data
    else:
        with pytest.raises(guard.FfmpegError):
            guard.load_manifest(path)


def test_hash_mismatch_never_executes_file(tmp_path, monkeypatch):
    path = tmp_path / "ffmpeg.exe"
    path.write_bytes(b"MZ tampered")
    monkeypatch.setattr(guard.subprocess, "run", lambda *a, **k: pytest.fail("executed"))
    with pytest.raises(guard.FfmpegError, match="SHA-256"):
        guard.verify_ffmpeg(path)


def _setup_download(monkeypatch, exe, *, zip_hash=None):
    manifest = guard.load_manifest()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr(manifest["assetName"][:-4] + "/bin/ffmpeg.exe", exe)
    payload = buffer.getvalue()
    manifest["zipSha256"] = zip_hash or hashlib.sha256(payload).hexdigest()
    manifest["binaries"]["ffmpeg.exe"] = hashlib.sha256(b"MZ good").hexdigest()
    monkeypatch.setattr(guard, "load_manifest", lambda: manifest)
    monkeypatch.setattr(guard.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(payload))
    monkeypatch.setattr(guard, "_run", lambda path, *args: {"-encoders": ENCODERS, "-L": NOTICE}.get(args[-1], LGPL))


@pytest.mark.parametrize("exe,zip_hash", [(b"MZ good", "0" * 64), (b"MZ evil", None)])
def test_bad_download_keeps_old_file_and_stops(tmp_path, monkeypatch, exe, zip_hash):
    _setup_download(monkeypatch, exe, zip_hash=zip_hash)
    path = tmp_path / "ffmpeg.exe"
    path.write_bytes(b"MZ old")
    with pytest.raises(guard.FfmpegError, match="SHA-256"):
        guard.ensure_ffmpeg(path, lambda _m: None)
    assert path.read_bytes() == b"MZ old"
    assert list(tmp_path.iterdir()) == [path]


def test_unknown_existing_file_is_replaced_not_reused(tmp_path, monkeypatch):
    _setup_download(monkeypatch, b"MZ good")
    path = tmp_path / "ffmpeg.exe"
    path.write_bytes(b"MZ some gpl build")
    guard.ensure_ffmpeg(path, lambda _m: None)
    assert path.read_bytes() == b"MZ good"


def test_bundled_binary_when_present():
    path = ROOT / "bin" / "ffmpeg.exe"
    if not path.is_file():
        pytest.skip("bin/ffmpeg.exe is not checked in")
    guard.verify_ffmpeg(path)
