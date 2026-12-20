"""검토에서 나온 앱 안 업데이트 FAIL 3건의 재발 방지 시험.

1) '다시 설치하기'가 이벤트 루프가 돌기 전에 안내를 띄워, 그때 부른 종료를 Qt 가 무시해 앱이 남는 것
2) 설치 화면에서 '모든 사용자용'을 고를 수 있어, 다음 Setup 이 옛 설치를 못 찾고 막히는 것
3) release.yml 에 빌드 출처 증명이 없어 서명 도구(publisher_sign.py)가 서명을 거절하는 것
"""
import re
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

import update_controller as uc
from conftest import ROOT
from test_restart_state import home, launch  # noqa: F401
from ssakkimchi import app as app_module
from ssakkimchi.app import SsakKimchiApp


# ---------------------------------------------------------------- 1) 안내는 이벤트 루프가 돈 뒤에 띄운다

def test_unfinished_update_notice_waits_for_the_event_loop(launch, monkeypatch, qapp):  # noqa: F811
    """start() 안에서 바로 띄우면 안내의 '다시 설치하기'가 부르는 quit 이 루프 시작 전이라 무시된다."""
    monkeypatch.setattr(SsakKimchiApp, "show_guide", lambda self: None)
    shown = []
    monkeypatch.setattr(uc.UpdateController, "announce_outcome", lambda self: setattr(self, "unfinished", "9.9.9") or "unfinished")
    monkeypatch.setattr(SsakKimchiApp, "_show_update_resume", lambda self, version: shown.append(version))
    app = launch()
    assert shown == [], "start() 가 끝나기 전에 안내를 띄웠다(이벤트 루프 전)"
    for _ in range(5):
        qapp.processEvents()
    assert shown == ["9.9.9"]
    assert app._update_target == "9.9.9"


# ---------------------------------------------------------------- 2) 모든 사용자용 설치

INSTALLER = (ROOT / "tools" / "installer.iss").read_text(encoding="utf-8-sig")
COMMON = (ROOT / "installer_common.iss").read_text(encoding="utf-8-sig")


def test_setup_cannot_be_installed_for_all_users():
    assert "PrivilegesRequiredOverridesAllowed" not in INSTALLER
    assert "PrivilegesRequiredOverridesAllowed" not in COMMON
    assert re.search(r"^PrivilegesRequired=lowest$", COMMON, re.M)


def test_existing_all_users_install_is_told_to_remove_it_first():
    code = INSTALLER[INSTALLER.index("[Code]"):]
    assert "InitializeWizard" in code
    # 32비트·64비트 두 보기 모두에서 이 앱의 제거 정보를 찾는다
    assert "RegKeyExists(HKLM32, Key)" in code and "RegKeyExists(HKLM64, Key)" in code
    assert "{#MyAppId}_is1" in code
    # Pascal Script 는 뒤에 나오는 함수를 부를 수 없다. 공용 파일의 함수는 이 파일 다음에 포함되므로 여기서 쓰면 컴파일이 깨진다(실제로 깨졌었다)
    body = code.split("procedure InitializeWizard")[1].split("\nfunction ")[0]
    assert "RegKeyExists(HKLM32, UninstallRegistryKey)" not in body
    assert "모든 사용자용" in code and "제거" in code
    assert "Abort" in code


# ---------------------------------------------------------------- 3) 빌드 출처 증명

WORKFLOW = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")


def test_release_workflow_attests_the_setup_before_publishing():
    assert re.search(r"^\s+id-token: write$", WORKFLOW, re.M) and re.search(r"^\s+attestations: write$", WORKFLOW, re.M)
    step = re.search(r"uses: actions/attest-build-provenance@([0-9a-f]{40})[^\n]*\n\s+with:\n\s+subject-path: ([^\n]+)", WORKFLOW)
    assert step, "빌드 출처 증명 단계가 없거나 커밋 해시로 고정돼 있지 않다"
    assert "Setup_SsakKimchiCapture_${{ env.APP_VERSION }}.exe" in step.group(2)
    assert WORKFLOW.index("attest-build-provenance") < WORKFLOW.index("name: Publish release")
    assert WORKFLOW.index("attest-build-provenance") > WORKFLOW.index("name: Sign setup")
