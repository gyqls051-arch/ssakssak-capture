import pytest
from PySide6.QtWidgets import QLabel, QPushButton

from ssakkimchi import exit_ad

LIVE = {"enabled": True, "image": "", "url": "https://www.offcut.dev/", "title": "OFFCUT STUDIO",
        "subtitle": "싹싹김치의 자매 브랜드", "desc": "프리미어 프로 컷편집 가속기", "button": "보러가기",
        "accent": "#E85D2C"}


@pytest.fixture
def banner(monkeypatch):
    monkeypatch.setattr(exit_ad, "_remote_image_path", None)
    return lambda **values: monkeypatch.setattr(exit_ad, "_remote_banner", {**LIVE, **values})


def test_ownership_text_from_live_promo_is_not_shown(banner):
    banner()
    dialog = exit_ad.ExitAdDialog()
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert exit_ad.AD_BADGE == "추천 도구 · AD" and exit_ad.AD_BADGE in texts
    assert exit_ad.BANNER_SUBTITLE in texts
    assert not any("자매" in text for text in texts)
    assert "프리미어 프로 컷편집 가속기" in texts


@pytest.mark.parametrize("key", ["title", "subtitle", "desc", "button"])
@pytest.mark.parametrize("text", ["싹싹김치 패밀리", "같은 팀이 만든 앱", "our sister brand"])
def test_ownership_text_falls_back_in_every_field(banner, key, text):
    banner(**{key: text})
    assert exit_ad._cfg(key, "기본") == "기본"


@pytest.mark.parametrize("url", ["http://www.offcut.dev/", "https://offcut.dev.evil.com/", "https://offcut.app",
                                 "https://user@offcut.dev/", "https://offcut.dev:8443/", "javascript:alert(1)",
                                 "https://offcut.dev/ x", "https://offcut.dev:bad/", "https://evil.com\\@offcut.dev/", 3])
def test_bad_remote_link_uses_builtin_link(banner, monkeypatch, url):
    banner(url=url)
    opened = []
    monkeypatch.setattr(exit_ad.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))
    exit_ad.ExitAdDialog()._open_link()
    assert opened == [exit_ad.BANNER_URL]


def test_good_link_is_kept(banner):
    banner(url="https://offcut.dev/studio?from=capture")
    assert exit_ad._cfg("url", exit_ad.BANNER_URL) == "https://offcut.dev/studio?from=capture"


def test_wrong_types_do_not_break_dialog(banner):
    banner(title=["x"], subtitle=1, desc={}, button=None, accent="red; } QWidget {", enabled="no")
    dialog = exit_ad.ExitAdDialog()
    assert exit_ad.BANNER_BUTTON in [button.text() for button in dialog.findChildren(QPushButton)]
    assert exit_ad._cfg("accent", exit_ad.BANNER_ACCENT) == exit_ad.BANNER_ACCENT
    assert exit_ad._cfg("enabled", True) is True
    banner(enabled=False)
    assert exit_ad._cfg("enabled", True) is False
