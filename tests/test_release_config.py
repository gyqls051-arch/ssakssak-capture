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


def test_requirements_are_pinned():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    for line in lines:
        assert not line or line.startswith("#") or re.match(r"[\w-]+==[\w.]+(;|$)", line), line
