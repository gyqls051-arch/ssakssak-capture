"""버전을 올릴 때 바꿔야 하는 곳이 서로 맞는지 본다. 하나라도 빠지면 이유를 말하고 실패한다.

  python tools/check_versions.py                        소스 세 곳이 같은지. version.json이 앞서 있지 않은지
  python tools/check_versions.py --tag v1.2.3           거기에 태그까지 같은지. 해당 버전의 배포 전 해시는 생략 가능
  python tools/check_versions.py --published <설치 파일>  version.json이 이 버전과 이 파일의 해시를 가리키는지

version.json은 이미 공개된 앱이 읽는다. 배포 전 메타데이터는 로컬 후보에만 둔다. 순서는 docs/release.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NUMBER = r"\d+\.\d+\.\d+"
# (파일, 찾을 모양, 있어야 하는 개수)
PLACES = (
    ("ssakkimchi/version.py", rf'^VERSION = "({NUMBER})"', 1),
    ("tools/installer.iss", rf'^#define MyAppVersion "({NUMBER})"', 1),
    ("version_info.txt", rf"'(?:FileVersion|ProductVersion)','({NUMBER})'", 2),
    ("version_info.txt", r"(?:filevers|prodvers)=\((\d+, *\d+, *\d+), *0\)", 2),
)
# 화면·파일 속성에 보이는 제품 이름. tokens.py 의 APP_NAME 하나를 기준으로 나머지가 같은지 본다.
PRODUCT_PLACES = (
    ("ssakkimchi/tokens.py", r'^APP_NAME = "([^"]+)"', 1),
    ("version_info.txt", r"'ProductName','([^']+)'", 1),
    ("version_info.txt", r"'InternalName','([^']+)'", 1),
    ("tools/installer.iss", r'^#define MyAppName "([^"]+)"', 1),
    (".github/workflows/release.yml", r'-Product "([^"]+)"', 2),
)
PACKAGE_USES_TOKEN = ("tools/package.py", '"-Product", APP_PRODUCT_NAME')


def _key(version: str) -> tuple:
    return tuple(map(int, version.split(".")))


def _product_problems(root: Path) -> list[str]:
    found, product = [], ""
    for name, pattern, count in PRODUCT_PLACES:
        text = (root / name).read_text(encoding="utf-8")
        values = re.findall(pattern, text, re.M)
        product = product or (values[0] if values else "")
        if len(values) != count:
            found.append(f"{name}: 제품 이름 {count}곳 가운데 {len(values)}곳만 찾음")
        found += [f"{name}: 제품 이름 {v!r} 인데 ssakkimchi/tokens.py 는 {product!r}" for v in values if v != product]
    name, needle = PACKAGE_USES_TOKEN
    if needle not in (root / name).read_text(encoding="utf-8"):
        found.append(f"{name}: 서명할 때 APP_PRODUCT_NAME 을 쓰지 않음")
    installer = (root / "tools/installer.iss").read_text(encoding="utf-8")
    common = root / "installer_common.iss"
    installer_text = installer + "\n" + (common.read_text(encoding="utf-8") if common.is_file() else "")
    if not re.search(r"^VersionInfoProductName=\{?#MyAppName\}", installer_text, re.M):
        found.append("tools/installer.iss: VersionInfoProductName 이 MyAppName 과 연결돼 있지 않음")
    return found


def problems(root: Path = ROOT, tag: str | None = None, setup: Path | None = None) -> list[str]:
    # package.py는 같은 GitHub 릴리스 태그 작업에서 별도의 인자 없이 이 검사를 호출한다.
    if tag is None and os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_EVENT_NAME") == "push":
        ref = os.environ.get("GITHUB_REF", "")
        if ref.startswith("refs/tags/"):
            tag = ref.removeprefix("refs/tags/")
    found, version = [], ""
    for name, pattern, count in PLACES:
        text = (root / name).read_text(encoding="utf-8")
        values = [re.sub(r", *", ".", v) for v in re.findall(pattern, text, re.M)]
        version = version or (values[0] if values else "")
        if len(values) != count:
            found.append(f"{name}: 버전 {count}곳 가운데 {len(values)}곳만 찾음")
        found += [f"{name}: {v} 인데 ssakkimchi/version.py 는 {version}" for v in values if v != version]
    found += _product_problems(root)
    if not version:
        return found
    if tag and tag != f"v{version}":
        found.append(f"태그 {tag} 인데 소스는 {version}")

    data = json.loads((root / "version.json").read_text(encoding="utf-8-sig"))
    latest, digest = str(data.get("latest_version", "")), str(data.get("sha256", ""))
    if not re.fullmatch(NUMBER, latest):
        return found + [f"version.json: latest_version 이 이상함: {latest!r}"]
    if data.get("release_tag") != f"v{latest}":
        found.append(f"version.json: release_tag {data.get('release_tag')} 인데 latest_version 은 {latest}")
    prepublication = setup is None and tag == f"v{version}" and latest == version and "sha256" not in data
    if not prepublication and not re.fullmatch(r"[0-9a-f]{64}", digest):
        found.append("version.json: sha256 이 64자리 소문자 해시가 아님")
    if _key(latest) > _key(version):
        found.append(f"version.json: {latest} 이 소스 {version} 보다 앞섬")
    if setup is not None:
        if latest != version:
            found.append(f"version.json: latest_version 이 아직 {latest} (공개한 것은 {version})")
        if setup.name != f"Setup_SsakKimchiCapture_{version}.exe":
            found.append(f"설치 파일 이름이 다름: {setup.name}")
        with setup.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                found.append("version.json: sha256 이 설치 파일과 다름")
    return found


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    options = dict(zip(argv[::2], argv[1::2]))
    if len(argv) % 2 or set(options) - {"--tag", "--published"} or any(not value for value in options.values()):
        print(__doc__)
        return 2
    setup = options.get("--published")
    found = problems(tag=options.get("--tag", ""), setup=Path(setup) if setup else None)
    for line in found:
        print(f"[version] {line}", file=sys.stderr)
    if not found:
        print("[version] 맞음")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
