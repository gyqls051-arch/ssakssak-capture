"""번들 ffmpeg.exe 확보와 라이선스 검사. 하나라도 어긋나면 예외로 빌드를 멈춘다.

기준값은 tools/ffmpeg-manifest.json 하나뿐이다. 버전을 올릴 때는 그 파일의 태그·자산명·
SHA-256과 THIRD_PARTY_LICENSES.md를 함께 바꾼다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

MANIFEST_PATH = Path(__file__).resolve().parent / "ffmpeg-manifest.json"
MAX_ZIP_BYTES = 400 * 1024 * 1024
LICENSE_ID = "LGPL-3.0-or-later"
FORBIDDEN_FLAGS = ("--enable-gpl", "--enable-nonfree", "--enable-libx264", "--enable-libx265")
FORBIDDEN_ENCODERS = ("libx264", "libx265")
APPROVED_MIRROR = ("gyqls051-arch/ssakssak-downloader", "ffmpeg-mirror-n9.1-20261215")


class FfmpegError(RuntimeError):
    """번들할 수 없는 ffmpeg. 잡아서 넘어가지 말 것."""


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    repository = data.get("repository")
    tag, asset = data.get("releaseTag", ""), data.get("assetName", "")
    upstream = (
        repository == "FFmpeg-Builds/FFmpeg-Builds"
        and re.fullmatch(r"autobuild-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}", tag)
    )
    if not upstream and (repository, tag) != APPROVED_MIRROR:
        raise FfmpegError(f"승인된 미러나 날짜로 고정된 업스트림 태그가 아닙니다: {tag!r}")
    if "-win64-lgpl" not in asset or not asset.endswith(".zip"):
        raise FfmpegError(f"LGPL win64 자산이 아닙니다: {asset!r}")
    expected = f"https://github.com/{repository}/releases/download/{tag}/{asset}"
    if data.get("downloadUrl") != expected:
        raise FfmpegError("downloadUrl이 저장소·태그·자산명과 맞지 않습니다.")
    if data.get("license") != LICENSE_ID:
        raise FfmpegError(f"라이선스 표기가 {LICENSE_ID}가 아닙니다: {data.get('license')!r}")
    for value in (data.get("zipSha256"), data.get("binaries", {}).get("ffmpeg.exe")):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise FfmpegError("ffmpeg SHA-256이 비어 있거나 올바르지 않습니다.")
    return data


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _run(path: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            [str(path), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FfmpegError(f"ffmpeg를 실행하지 못했습니다: {exc}") from exc
    if result.returncode:
        raise FfmpegError(f"ffmpeg {' '.join(args)} 실패 (rc={result.returncode})")
    return result.stdout.decode("utf-8", "replace")


def check_license_text(version_output: str, encoders_output: str) -> None:
    """-version / -encoders 출력 검사.

    LGPL 빌드의 구성에는 '--disable-libx264'가 적혀 있으므로 'libx264' 글자만 찾으면 안 된다.
    비활성 표기는 통과시키고, 켜는 옵션과 실제 인코더 목록을 막는다.
    """
    match = re.search(r"^\s*configuration:(.*)$", version_output, re.MULTILINE)
    if not match or not match[1].strip():
        raise FfmpegError("ffmpeg 구성 정보를 읽지 못해 라이선스를 확인할 수 없습니다.")
    flags = match[1].split()
    found = [flag for flag in FORBIDDEN_FLAGS if flag in flags]
    names = {parts[1] for parts in map(str.split, encoders_output.splitlines()) if len(parts) > 1}
    found += [name for name in names if name.startswith(FORBIDDEN_ENCODERS)]
    if found:
        raise FfmpegError("GPL/nonfree ffmpeg는 배포할 수 없습니다: " + ", ".join(sorted(found)))
    if "--enable-version3" not in flags:
        raise FfmpegError("--enable-version3가 없어 LGPL 3.0 빌드로 확인할 수 없습니다.")
    if "libopenh264" not in names:
        raise FfmpegError("소프트웨어 H.264 인코더(libopenh264)가 없는 ffmpeg입니다.")


def check_license_notice(license_output: str) -> None:
    """-L 출력이 고지 문서의 LICENSE_ID(LGPL 3.0 이상)와 같은지 확인한다."""
    text = " ".join(license_output.split())
    if ("GNU Lesser General Public License" not in text
            or "either version 3 of the License, or (at your option) any later version" not in text):
        raise FfmpegError(f"ffmpeg -L 출력이 {LICENSE_ID}와 맞지 않습니다.")


def verify_ffmpeg(path: Path, manifest: dict | None = None) -> None:
    """고정 해시를 먼저 확인하고, 맞을 때만 실행해 라이선스를 검사한다."""
    manifest = manifest or load_manifest()
    path = Path(path)
    if not path.is_file():
        raise FfmpegError(f"ffmpeg가 없습니다: {path}")
    actual, expected = sha256_file(path), manifest["binaries"]["ffmpeg.exe"]
    if actual != expected:
        raise FfmpegError(f"ffmpeg.exe SHA-256 불일치\n  expected: {expected}\n  actual:   {actual}")
    check_license_text(_run(path, "-version"), _run(path, "-hide_banner", "-encoders"))
    check_license_notice(_run(path, "-hide_banner", "-L"))


def _download(url: str, target: Path) -> None:
    size = 0
    with urllib.request.urlopen(url, timeout=180) as response, open(target, "wb") as out:
        for block in iter(lambda: response.read(1024 * 1024), b""):
            size += len(block)
            if size > MAX_ZIP_BYTES:
                raise FfmpegError("ffmpeg 압축 파일이 예상보다 큽니다.")
            out.write(block)


def ensure_ffmpeg(path: Path, log=print) -> None:
    """path에 고정된 LGPL ffmpeg를 둔다. 기준과 다른 기존 파일은 검증된 파일로 교체한다."""
    manifest = load_manifest()
    path = Path(path)
    if path.is_file():
        if sha256_file(path) == manifest["binaries"]["ffmpeg.exe"]:
            verify_ffmpeg(path, manifest)
            log(f"ffmpeg 확인 완료: {manifest['ffmpegVersion']} ({manifest['license']})")
            return
        log("기존 bin/ffmpeg.exe가 고정된 LGPL 파일과 달라 새로 받습니다.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ffmpeg-", dir=path.parent) as tmp:
        archive, candidate = Path(tmp) / "ffmpeg.zip", Path(tmp) / "ffmpeg.exe"
        log(f"ffmpeg 다운로드: {manifest['downloadUrl']}")
        _download(manifest["downloadUrl"], archive)
        actual = sha256_file(archive)
        if actual != manifest["zipSha256"]:
            raise FfmpegError(
                f"ffmpeg zip SHA-256 불일치\n  expected: {manifest['zipSha256']}\n  actual:   {actual}")
        member = manifest["assetName"].removesuffix(".zip") + "/bin/ffmpeg.exe"
        with zipfile.ZipFile(archive) as bundle, open(candidate, "wb") as out:
            with bundle.open(member) as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    out.write(block)
        verify_ffmpeg(candidate, manifest)
        os.replace(candidate, path)
    log(f"ffmpeg 준비 완료: {manifest['ffmpegVersion']} ({manifest['license']})")
