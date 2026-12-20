import re

from conftest import ROOT
from ssakkimchi.version import VERSION

WORKFLOW = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")


def test_versions_match_everywhere():
    assert f'#define MyAppVersion "{VERSION}"' in (ROOT / "tools/installer.iss").read_text(encoding="utf-8")
    assert f"'ProductVersion','{VERSION}'" in (ROOT / "version_info.txt").read_text(encoding="utf-8")


def test_workflow_has_no_hardcoded_app_version():
    assert not re.search(r'-Version\s+"?\d|_\d+\.\d+\.\d+\.exe', WORKFLOW)
    assert WORKFLOW.count("-Version $env:APP_VERSION") == 2


def test_unsigned_build_is_draft_and_never_announced():
    steps = {step.splitlines()[0].strip(): step for step in WORKFLOW.split("      - name: ")[1:]}
    condition = "if: steps.signing.outputs.signed == 'true'"
    for name in ("Sign inner application", "Sign setup", "Bump version.json for auto-update"):
        assert condition in steps[name]
    assert "if ($env:SIGNED -ne 'true')" in steps["Publish release"] and "--draft" in steps["Publish release"]


def test_workflow_forces_utf8_encoding():
    assert 'PYTHONUTF8: "1"' in WORKFLOW
    assert 'PYTHONIOENCODING: "utf-8"' in WORKFLOW


def test_release_python_is_the_windows_available_version_and_license_matches():
    match = re.search(r"python-version:\s*'(\d+\.\d+\.\d+)'", WORKFLOW)
    assert match is not None
    # 2026-12-20 versions-manifest.json에서 win32 x64가 있는 마지막 3.12 (docs/release.md).
    assert match.group(1) == "3.12.10"
    licenses = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    assert f"CPython {match.group(1)}" in licenses
    assert f"python/{match.group(1)}/Python-{match.group(1)}.tar.xz" in licenses


def test_requirements_are_pinned_with_hashes():
    entries = []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            assert entries, line
            entries[-1] += " " + line.strip().rstrip("\\").strip()
        else:
            entries.append(line.strip().rstrip("\\").strip())
    assert entries
    for entry in entries:
        assert re.fullmatch(r"[\w-]+==[\w.]+(\s+--hash=sha256:[0-9a-f]{64})+", entry), entry


def test_ci_installs_only_hash_pinned_requirements():
    assert "pip install --require-hashes -r requirements.txt" in WORKFLOW
    assert "--upgrade pip" not in WORKFLOW
