from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QImage,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QWidget

from . import ui
from .capture_exclude import exclude_from_capture
from .capture_core import active_screen_info, grab_qimage
from .coords import screen_physical_geometry
from .logging_setup import get_logger
from .tokens import COLORS


log = get_logger("region_capture")
DIM_COLOR = QColor(25, 24, 30, 110)


class _ScreenSurface(QWidget):
    """한 모니터를 덮는 선택 화면 한 장.

    freeze 모드(부분 캡처/OCR): begin() 시점에 그 모니터 화면을 얼려 배경으로 깔고,
    확정 시 얼린 이미지에서 크롭한다 → hide/컴포지터 타이밍 레이스 없음,
    드래그 중 화면이 변해도 '열었을 때 본 그대로' 캡처됨.
    live 모드(녹화/GIF/스크롤 영역 선택): rect만 emit하므로 얼리지 않고
    반투명 딤 + 구멍 방식으로 라이브 화면을 보여준다.
    """

    def __init__(self, controller: "RegionCaptureOverlay | None" = None) -> None:
        super().__init__()
        self._controller = controller
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self._screen = None
        self._virtual_geom, self._dpr = QRect(), 1.0
        self._screen, self._virtual_geom, self._dpr = active_screen_info()
        self.setGeometry(self._virtual_geom)
        self._start: QPoint | None = None
        self._end: QPoint | None = None
        self._cursor_pos = QPoint(0, 0)
        self._frozen: QImage | None = None
        self._frozen_pm = QPixmap()
        self._keyboard_grabbed = False
        exclude_from_capture(self)  # 녹화 중에 영역을 골라도 영상에 찍히지 않게

    def configure(self, screen) -> None:
        self._screen = screen
        if screen is not None:
            self._virtual_geom = QRect(screen.geometry())
            self._dpr = float(screen.devicePixelRatio() or 1.0)
        else:
            self._virtual_geom = QRect()
            self._dpr = 1.0
        self.setGeometry(self._virtual_geom)

    def begin_surface(self, freeze: bool = True) -> None:
        self._start = None
        self._end = None
        self._frozen = None
        self._frozen_pm = QPixmap()
        if freeze and self._screen is not None:
            phys = screen_physical_geometry(self._screen)
            img = grab_qimage(
                {
                    "left": phys.x(),
                    "top": phys.y(),
                    "width": phys.width(),
                    "height": phys.height(),
                }
            )
            # grab 실패 시 라이브 모드로 자연 폴백 (기존 동작)
            if img is not None and not img.isNull():
                # 화면마다 QImage와 QPixmap을 둘 다 들고 있지 않는다. 고른 화면만 확정 때 QImage로 바꾼다.
                pm = QPixmap.fromImage(img)
                pm.setDevicePixelRatio(self._dpr)
                self._frozen_pm = pm
        self.show()
        self.raise_()

    def end_session(self) -> None:
        self._release_keyboard()
        self._start = None
        self._end = None
        self._frozen = None
        self._frozen_pm = QPixmap()
        self.hide()

    def _grab_keyboard(self) -> None:
        if not self._keyboard_grabbed:
            self.grabKeyboard()
            self._keyboard_grabbed = True

    def _release_keyboard(self) -> None:
        if self._keyboard_grabbed:
            self.releaseKeyboard()
            self._keyboard_grabbed = False

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._release_keyboard()
        # 얼린 프레임은 표시 중에만 유지
        self._frozen = None
        self._frozen_pm = QPixmap()

    def closeEvent(self, event) -> None:
        # 창 닫기(Alt+F4 등)도 다른 모니터의 선택 창까지 함께 닫고 취소로 알린다.
        self._controller._cancel()
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self._controller._cancel()
        else:
            super().keyPressEvent(event)

    def _clamp(self, pos: QPoint) -> QPoint:
        rect = self.rect()
        return QPoint(
            max(rect.left(), min(pos.x(), rect.right())),
            max(rect.top(), min(pos.y(), rect.bottom())),
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._controller._activate(self)
            self._start = self._clamp(event.position().toPoint())
            self._end = self._start
            self.update()
        elif event.button() == Qt.RightButton:
            self._controller._cancel()

    def mouseMoveEvent(self, event) -> None:
        self._cursor_pos = event.position().toPoint()
        if self._start is not None:
            self._end = self._clamp(self._cursor_pos)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self._start is None:
            return
        self._end = self._clamp(event.position().toPoint())
        rect = self._selection_rect()
        frozen = self._frozen_image()  # hide()가 프레임을 비우기 전에 잡아둔다
        if rect.width() >= 2 and rect.height() >= 2:
            self._controller._finish(self, rect, frozen)
        else:
            self._controller._cancel()

    def _frozen_image(self) -> QImage | None:
        if self._frozen is not None:
            return self._frozen
        if self._frozen_pm.isNull():
            return None
        image = self._frozen_pm.toImage()
        image.setDevicePixelRatio(1.0)
        return image

    def _selection_rect(self) -> QRect:
        if self._start is None or self._end is None:
            return QRect()
        # normalized()는 거꾸로 끈 영역을 양쪽 끝에서 1픽셀씩 줄인다.
        return QRect.span(self._start, self._end)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)

        if not self._frozen_pm.isNull():
            painter.drawPixmap(0, 0, self._frozen_pm)

        if self._start is not None and self._end is not None:
            rect = self._selection_rect()
            if self._frozen_pm.isNull():
                # 라이브 모드: 전체 딤 후 선택 영역을 투명 구멍으로
                painter.fillRect(self.rect(), DIM_COLOR)
                painter.setCompositionMode(QPainter.CompositionMode_Clear)
                painter.fillRect(rect, Qt.transparent)
                painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            else:
                # frozen 모드: 선택 영역 바깥 4개 조각만 딤
                # (얼린 픽스맵 부분 재드로우보다 좌표 모호성이 없음)
                self._dim_outside(painter, rect)

            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(COLORS["ink"]), 1))
            painter.drawRect(rect.adjusted(-3, -3, 2, 2))
            painter.setPen(QPen(QColor(COLORS["mint"]), 2))
            painter.drawRect(rect.adjusted(-1, -1, 1, 1))

            self._draw_size_badge(painter, rect)
        else:
            painter.fillRect(self.rect(), DIM_COLOR)
            self._draw_hint(painter)

    def _dim_outside(self, painter: QPainter, sel: QRect) -> None:
        full = self.rect()
        painter.setPen(Qt.NoPen)
        painter.setBrush(DIM_COLOR)
        top = QRect(full.x(), full.y(), full.width(), sel.y() - full.y())
        bottom = QRect(
            full.x(), sel.y() + sel.height(),
            full.width(), full.y() + full.height() - (sel.y() + sel.height()),
        )
        left = QRect(full.x(), sel.y(), sel.x() - full.x(), sel.height())
        right = QRect(
            sel.x() + sel.width(), sel.y(),
            full.x() + full.width() - (sel.x() + sel.width()), sel.height(),
        )
        for r in (top, bottom, left, right):
            if r.width() > 0 and r.height() > 0:
                painter.fillRect(r, DIM_COLOR)

    def _draw_hint(self, painter: QPainter) -> None:
        ui.paint_capsule(painter, "이 모니터에서 드래그해 영역 선택 · Esc·우클릭 취소",
                         QPoint(self.width() // 2, self.height() - 78), self.rect())

    def _draw_size_badge(self, painter: QPainter, rect: QRect) -> None:
        y = rect.y() - 26
        if y < 22:  # 위쪽에 자리가 없으면 선택 영역 안에 둔다
            y = rect.y() + 26
        # 저장되는 그림의 픽셀 수(물리 픽셀). 배율이 100%가 아니어도 실제 결과와 같게 보인다.
        w = max(1, int(round(rect.width() * self._dpr)))
        h = max(1, int(round(rect.height() * self._dpr)))
        ui.paint_capsule(painter, f"{w} × {h}",
                         QPoint(rect.x() + 48, y), self.rect(), px=13)

    def _crop_frozen(self, frozen: QImage, local_rect: QRect) -> QImage:
        """얼린 프레임(활성 화면의 물리 픽셀)에서 논리 선택 영역을 크롭.

        오버레이와 얼린 프레임이 같은 화면을 덮으므로
        로컬 논리 좌표 × dpr = 프레임 내 물리 좌표 (한 화면 안에선 정확)."""
        dpr = self._dpr
        phys = QRect(
            int(round(local_rect.x() * dpr)),
            int(round(local_rect.y() * dpr)),
            max(1, int(round(local_rect.width() * dpr))),
            max(1, int(round(local_rect.height() * dpr))),
        ).intersected(frozen.rect())
        if phys.isEmpty():
            return QImage()
        return frozen.copy(phys)

    def _grab(self, qrect: QRect) -> QImage:
        """라이브 폴백: 화면에서 직접 grab (frozen 실패 시에만)."""
        if self._screen is not None:
            origin = screen_physical_geometry(self._screen).topLeft()
        else:
            origin = QPoint(
                int(round(self._virtual_geom.x() * self._dpr)),
                int(round(self._virtual_geom.y() * self._dpr)),
            )
        dpr = self._dpr
        region = {
            "left": origin.x() + int(round(qrect.x() * dpr)),
            "top": origin.y() + int(round(qrect.y() * dpr)),
            "width": max(1, int(round(qrect.width() * dpr))),
            "height": max(1, int(round(qrect.height() * dpr))),
        }
        return grab_qimage(region) or QImage()


class RegionCaptureOverlay(_ScreenSurface):
    """모든 모니터를 덮는 드래그 영역 선택 오버레이.

    모니터마다 별도 창(_ScreenSurface)을 띄워 각 화면에서 마우스 이벤트를 받는다
    (가상 데스크톱을 한 창으로 덮으면 Qt6가 듀얼모니터에서 mouse event를 못 받음).
    선택은 끌기를 시작한 모니터 안에서만 이뤄지고, 끝내거나 취소하면 모든 창이 함께 닫힌다."""

    captured = Signal(QImage)
    region_selected = Signal(QRect, object)  # (논리 좌표 영역, 그 영역이 있는 QScreen)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._controller = self
        self._extra_surfaces: list[_ScreenSurface] = []
        self._filter_installed = False

    def surfaces(self) -> list[_ScreenSurface]:
        """지금 이 선택 화면을 이루는 모니터별 창 목록."""
        return [self, *self._extra_surfaces]

    def begin(self, freeze: bool = True, require_excluded: bool = False) -> int:
        """모든 모니터의 선택 창을 띄운다. 중간에 실패하면 모든 창과 프레임을 정리하고 취소로 알린다.
        require_excluded(녹화 중)이면 녹화 화면에서 뺄 수 없는 보조 모니터에는 창을 띄우지 않는다."""
        try:
            return self._begin(freeze, require_excluded)
        except Exception:
            log.exception("region overlay begin failed")
            self._hide_all()
            self.cancelled.emit()
            return 0

    def _begin(self, freeze: bool, require_excluded: bool) -> int:
        self._hide_all()
        screens = [s for s in QGuiApplication.screens() if s is not None]
        if screens:
            active = QGuiApplication.screenAt(QCursor.pos())
            if active not in screens:
                primary = QGuiApplication.primaryScreen()
                active = primary if primary in screens else screens[0]
            self.configure(active)
            others = [s for s in screens if s is not active]
            while len(self._extra_surfaces) > len(others):
                extra = self._extra_surfaces.pop()
                extra.end_session()
                extra.deleteLater()
            while len(self._extra_surfaces) < len(others):
                self._extra_surfaces.append(_ScreenSurface(self))
            for surface, screen in zip(self._extra_surfaces, others):
                surface.configure(screen)
        else:
            screen, geom, dpr = active_screen_info()
            self.configure(screen)
            if screen is None:
                self._virtual_geom, self._dpr = geom, dpr
                self.setGeometry(geom)
            for extra in self._extra_surfaces:
                extra.end_session()
                extra.deleteLater()
            self._extra_surfaces.clear()
        allowed = [self]
        for surface in self._extra_surfaces:
            if require_excluded and not exclude_from_capture(surface):
                surface.end_session()
                continue
            allowed.append(surface)
        self._install_filter()
        for surface in allowed:
            surface.begin_surface(freeze)
        self._activate(self)
        return len(allowed)

    def dismiss(self) -> None:
        """선택 중이 아닐 때(앱 종료 등) 남은 선택 창과 프레임을 소리 없이 정리한다."""
        self._hide_all()

    def _install_filter(self) -> None:
        app = QApplication.instance()
        if app is not None and not self._filter_installed:
            app.installEventFilter(self)
            self._filter_installed = True

    def _remove_filter(self) -> None:
        app = QApplication.instance()
        if app is not None and self._filter_installed:
            app.removeEventFilter(self)
            self._filter_installed = False

    def eventFilter(self, watched, event) -> bool:
        if (self._filter_installed and event.type() == QEvent.KeyPress
                and event.key() == Qt.Key_Escape and any(s.isVisible() for s in self.surfaces())):
            self._cancel()
            return True
        return super().eventFilter(watched, event)

    def _activate(self, surface: _ScreenSurface) -> None:
        if not surface.isVisible():
            return
        for other in self.surfaces():
            if other is not surface:
                other._release_keyboard()
        surface.raise_()
        surface.activateWindow()
        surface.setFocus(Qt.OtherFocusReason)
        surface._grab_keyboard()

    def _hide_all(self) -> None:
        self._remove_filter()
        for surface in self.surfaces():
            try:
                surface.end_session()
            except Exception:
                log.exception("region overlay cleanup failed")

    def _cancel(self) -> None:
        self._hide_all()
        self.cancelled.emit()

    def _finish(self, source: _ScreenSurface, rect: QRect, frozen: QImage | None) -> None:
        global_rect = QRect(
            source._virtual_geom.x() + rect.x(),
            source._virtual_geom.y() + rect.y(),
            rect.width(),
            rect.height(),
        )
        self._hide_all()
        try:
            self.region_selected.emit(global_rect, source._screen)
            image = source._crop_frozen(frozen, rect) if frozen is not None else source._grab(rect)
            self.captured.emit(image)
        except Exception:
            log.exception("region overlay finish failed")
            self._hide_all()
            self.cancelled.emit()
