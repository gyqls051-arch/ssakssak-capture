import io
import urllib.request
import urllib.response
from email.message import Message

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton

from ssakkimchi import exit_ad

LIVE = {"enabled": True, "image": "", "url": "https://www.offcut.dev/", "title": "OFFCUT STUDIO",
        "subtitle": "싹싹김치의 자매 브랜드", "desc": "프리미어 프로 컷편집 가속기", "button": "보러가기",
        "accent": "#E85D2C"}


@pytest.fixture
def banner(monkeypatch):
    monkeypatch.setattr(exit_ad, "_remote_image_path", None)
    return lambda **values: monkeypatch.setattr(exit_ad, "_remote_banner", {**LIVE, **values})


@pytest.fixture
def no_image(monkeypatch, tmp_path):
    """이미지 파일을 읽지 못할 때의 글 배너."""
    monkeypatch.setattr(exit_ad, "_asset_dir", lambda: tmp_path)


def test_ownership_text_from_live_promo_is_not_shown(banner, no_image):
    banner()
    dialog = exit_ad.ExitAdDialog()
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert exit_ad.AD_BADGE == "추천 도구 · AD" and exit_ad.AD_BADGE in texts
    assert exit_ad.BANNER_SUBTITLE in texts
    assert not any("자매" in text for text in texts)
    assert "프리미어 프로 컷편집 가속기" in texts


@pytest.mark.parametrize("key", ["title", "desc", "button"])
@pytest.mark.parametrize("text", ["싹싹김치 패밀리", "같은 팀이 만든 앱", "our sister brand"])
def test_ownership_text_falls_back_in_every_field(banner, key, text):
    banner(**{key: text})
    assert exit_ad._cfg(key, "기본") == "기본"


@pytest.mark.parametrize("url", ["https://offcut.dev/other", "https://offcut.dev.evil.com/", "javascript:alert(1)", "", 3])
def test_only_the_builtin_link_is_opened(banner, monkeypatch, url):
    banner(url=url)
    opened = []
    monkeypatch.setattr(exit_ad.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))
    dialog = exit_ad.ExitAdDialog()
    QTest.mouseClick(dialog.findChild(QLabel, "AdImage"), Qt.LeftButton)
    dialog = exit_ad.ExitAdDialog()
    next(b for b in dialog.findChildren(QPushButton) if b.text() != "닫기").click()
    assert opened == ["https://www.offcut.dev/"] * 2


def test_bundled_image_shows_without_network(monkeypatch):
    """원격 설정을 하나도 받지 못한 상태."""
    monkeypatch.setattr(exit_ad, "_remote_banner", {})
    monkeypatch.setattr(exit_ad, "_remote_image_path", None)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("network"))
    dialog = exit_ad.ExitAdDialog()
    dialog.show()
    image = dialog.findChild(QLabel, "AdImage")
    badge = dialog.findChild(QLabel, "AdBadge")
    assert image.isVisible() and not image.pixmap().isNull()
    assert image.width() / image.height() == pytest.approx(720 / 540, abs=0.01)
    assert image.accessibleName() == "광고: OFFCUT 사이트 열기"
    assert badge.isVisible() and "AD" in badge.text()
    parts = [image, badge, *dialog.findChildren(QPushButton)]
    for part in parts:  # AD 표시와 닫기 단추를 이미지가 가리지 않는다
        area = QRect(part.mapTo(dialog, QPoint(0, 0)), part.size())
        assert dialog.rect().contains(area)
        assert not any(area.intersects(QRect(other.mapTo(dialog, QPoint(0, 0)), other.size()))
                       for other in parts if other is not part)
    QTest.keyClick(dialog, Qt.Key_Escape)
    assert not dialog.isVisible()


@pytest.mark.parametrize("room", [(1920, 1040), (1280, 680), (683, 344), (640, 360)])
def test_image_fits_small_screens_without_distortion(room):
    size = exit_ad._fit(QSize(720, 540), QSize(*room))
    assert size.width() <= min(520, room[0])
    assert size.height() + exit_ad._AROUND_IMAGE_PX <= room[1]
    assert size.width() / size.height() == pytest.approx(4 / 3, abs=0.01)


def test_unreadable_remote_image_falls_back_to_the_bundled_one(banner, monkeypatch, tmp_path):
    banner()
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    monkeypatch.setattr(exit_ad, "_remote_image_path", bad)
    assert exit_ad.ExitAdDialog().findChild(QLabel, "AdImage") is not None


def test_wrong_types_do_not_break_dialog(banner):
    banner(title=["x"], subtitle=1, desc={}, button=None, accent="red; } QWidget {", enabled="no")
    dialog = exit_ad.ExitAdDialog()
    assert exit_ad.BANNER_BUTTON in [button.text() for button in dialog.findChildren(QPushButton)]
    assert exit_ad._cfg("accent", exit_ad.BANNER_ACCENT) == exit_ad.BANNER_ACCENT
    assert exit_ad._cfg("enabled", True) is True
    banner(enabled=False)
    assert exit_ad._cfg("enabled", True) is False


def test_remote_subtitle_is_always_ignored(banner, no_image):
    banner(subtitle="싹싹김치가 만든 브랜드")
    texts = [label.text() for label in exit_ad.ExitAdDialog().findChildren(QLabel)]
    assert "싹싹김치가 만든 브랜드" not in texts
    assert exit_ad.BANNER_SUBTITLE in texts and exit_ad.AD_BADGE in texts


@pytest.fixture
def https(monkeypatch):
    """실제 opener를 쓰되 네트워크 대신 정해 둔 응답을 돌려준다."""
    calls, reply = [], {"status": 200, "body": b"image", "location": ""}

    def https_open(self, req):
        calls.append((req.full_url, req.timeout))
        headers = Message()
        if reply["location"]:
            headers["Location"] = reply["location"]
        resp = urllib.response.addinfourl(io.BytesIO(reply["body"]), headers, req.full_url, reply["status"])
        resp.msg = ""
        return resp

    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", https_open)
    monkeypatch.setattr(exit_ad, "_remote_image_path", None)
    return calls, reply


@pytest.mark.parametrize("host", ["ssakkimchi.com", "www.ssakkimchi.com"])
def test_image_from_allowed_host_is_used(https, host):
    exit_ad._fetch_remote_image(f"https://{host}/ad.webp")
    assert https[0] == [(f"https://{host}/ad.webp", exit_ad._PROMO_TIMEOUT)]
    assert exit_ad._remote_image_path.suffix == ".webp"
    assert exit_ad._remote_image_path.read_bytes() == b"image"


@pytest.mark.parametrize("url", ["https://elsewhere.example/image.png", "http://www.ssakkimchi.com/a.png",
                                 "https://ssakkimchi.com.evil.com/a.png", "https://www.offcut.dev/a.png",
                                 "https://user@ssakkimchi.com/a.png", "https://ssakkimchi.com:8443/a.png",
                                 "file:///C:/a.png", "", None])
def test_image_from_other_place_is_never_requested(https, url):
    exit_ad._fetch_remote_image(url)
    assert https[0] == [] and exit_ad._remote_image_path is None


@pytest.mark.parametrize("target", ["https://elsewhere.example/a.png", "https://ssakkimchi.com/b.png"])
def test_image_redirect_is_refused(https, target):
    calls, reply = https
    reply.update(status=302, location=target)
    exit_ad._fetch_remote_image("https://www.ssakkimchi.com/a.png")
    assert len(calls) == 1 and exit_ad._remote_image_path is None


def test_oversized_image_is_refused(https, monkeypatch):
    monkeypatch.setattr(exit_ad, "_IMAGE_MAX_BYTES", 4)
    exit_ad._fetch_remote_image("https://www.ssakkimchi.com/a.png")
    assert len(https[0]) == 1 and exit_ad._remote_image_path is None
