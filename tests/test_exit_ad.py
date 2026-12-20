import inspect
import urllib.request
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton

from ssakkimchi import exit_ad


def test_banner_is_baked_in_and_has_no_remote_override_path():
    source = inspect.getsource(exit_ad)
    for token in ("promo.json", "PROMO_URL", "fetch_remote_banner", "forget_remote_banner",
                  "_remote_banner", "_remote_image_path", "urllib.request"):
        assert token not in source
    assert exit_ad.BANNER_URL == "https://www.offcut.dev/"
    assert (Path(exit_ad._asset_dir()) / exit_ad.BANNER_IMAGE).is_file()


def test_only_the_builtin_link_is_opened(monkeypatch):
    opened = []
    monkeypatch.setattr(exit_ad.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))
    dialog = exit_ad.ExitAdDialog()
    QTest.mouseClick(dialog.findChild(QLabel, "AdImage"), Qt.LeftButton)
    dialog = exit_ad.ExitAdDialog()
    next(b for b in dialog.findChildren(QPushButton) if b.text() != "닫기").click()
    assert opened == ["https://www.offcut.dev/"] * 2


def test_bundled_image_shows_without_network(monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("network"))
    monkeypatch.setattr(urllib.request, "build_opener", lambda *a, **k: pytest.fail("network"))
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


def test_missing_bundled_image_uses_builtin_text_card(monkeypatch, tmp_path):
    monkeypatch.setattr(exit_ad, "_asset_dir", lambda: tmp_path)
    dialog = exit_ad.ExitAdDialog()
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert exit_ad.BANNER_TITLE in texts
    assert exit_ad.BANNER_SUBTITLE in texts
    assert exit_ad.BANNER_DESC in texts
    assert exit_ad.AD_BADGE in texts
    assert exit_ad.BANNER_BUTTON in [button.text() for button in dialog.findChildren(QPushButton)]


def test_close_button_is_large_and_easy_to_find(qapp):
    dialog = exit_ad.ExitAdDialog()
    dialog.show()
    close = next(b for b in dialog.findChildren(QPushButton) if b.text() == "닫기")
    assert close.height() >= 48 and close.width() >= 112
    dialog.close()


@pytest.mark.parametrize("room", [(1920, 1040), (1280, 680), (683, 344), (640, 360)])
def test_image_fits_small_screens_without_distortion(room):
    size = exit_ad._fit(QSize(720, 540), QSize(*room))
    assert size.width() <= min(520, room[0])
    assert size.height() + exit_ad._AROUND_IMAGE_PX <= room[1]
    assert size.width() / size.height() == pytest.approx(4 / 3, abs=0.01)
