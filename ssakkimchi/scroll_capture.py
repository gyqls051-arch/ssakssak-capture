from typing import List, Optional

from PySide6.QtCore import QObject, QRect, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage

import numpy as np
from PIL import Image, ImageChops, ImageStat

import mss

from .coords import logical_to_physical_rect
from .logging_setup import get_logger
from .stitch import EDGE_THRESHOLD, SCROLLBAR_PX, changed_in_place, stitch_frames
from .threads import release
from .toast import Toast

try:
    from pynput import keyboard as _pkb
except Exception:
    _pkb = None


log = get_logger("scroll")

CAPTURE_INTERVAL_MS = 180
MAX_FRAMES = 120
IDLE_FRAMES_TO_STOP = 12
MIN_DIFF_TO_KEEP = 1.2
MOVED_ROWS_TO_KEEP = 0.08  # 거의 빈 화면은 평균 차이가 작아도 바뀐 줄이 이만큼이면 스크롤로 본다
WAIT_FOR_SCROLL_FRAMES = 166  # 첫 스크롤을 약 30초 기다린다
NO_SCROLL = "스크롤이 없어 캡처를 취소했습니다"
NOT_JOINED = "스크롤한 화면을 이어 붙이지 못했습니다 · 다시 캡처해 주세요"


class _StitchWorker(QThread):
    """프레임 이어붙이기를 UI 스레드 밖에서 — 겹침 탐색(numpy)이 수 초 걸릴 수 있음.

    QImage 생성은 비GUI 스레드에서 안전 (QPixmap만 금지)."""

    done = Signal(QImage, bool)
    failed = Signal()

    def __init__(self, frames: List[Image.Image]) -> None:
        super().__init__()
        self._frames = frames

    def run(self) -> None:
        try:
            result = stitch_frames(self._frames, self.isInterruptionRequested)
            if self.isInterruptionRequested():
                return
            if result is None:
                self.failed.emit()
                return
            self.done.emit(ScrollCaptureController._pil_to_qimage(result.image), result.complete)
        except Exception:
            log.exception("stitching failed")
            self.failed.emit()


class ScrollCaptureController(QObject):
    finished = Signal(QImage, bool, bool)  # (이미지, 빠짐없이 이어졌는지, 한도에 닿아 도중에 멈췄는지)
    cancelled = Signal(str)          # 사용자에게 보여 줄 이유
    progress = Signal(int)
    _esc_pressed = Signal()

    def __init__(self, region_rect: QRect, screen=None, parent=None) -> None:
        super().__init__(parent)
        phys = logical_to_physical_rect(region_rect, screen)
        self._mss_region = {
            "left": phys.x(),
            "top": phys.y(),
            "width": phys.width(),
            "height": phys.height(),
        }
        # 키 입력은 pynput 스레드에서 온다 → 화면 스레드로 넘겨 취소한다.
        self._esc_pressed.connect(self.cancel, Qt.QueuedConnection)
        self._frames: List[Image.Image] = []
        self._idle_count = 0
        self._timer = QTimer(self)
        self._timer.setInterval(CAPTURE_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)
        self._sct = None
        self._key_listener = None
        self._finalized = False
        self._hit_limit = False
        self._stitch_worker: Optional[_StitchWorker] = None

    def start(self) -> None:
        self._sct = mss.mss()
        new_frame = self._grab_frame()
        if new_frame is not None:
            self._frames.append(new_frame)
            self.progress.emit(len(self._frames))
        self._timer.start()
        self._start_key_listener()
        Toast.show_text("페이지를 스크롤하세요 · ESC 취소 · 멈추면 자동 종료", duration_ms=2400)

    def _start_key_listener(self) -> None:
        if _pkb is None:
            return
        try:
            self._key_listener = _pkb.Listener(on_press=self._on_key_press)
            self._key_listener.start()
        except Exception:
            self._key_listener = None

    def _stop_key_listener(self) -> None:
        if self._key_listener is not None:
            try:
                self._key_listener.stop()
            except Exception:
                pass
            self._key_listener = None

    def _on_key_press(self, key) -> None:
        try:
            if key == _pkb.Key.esc:
                self._esc_pressed.emit()
        except Exception:
            pass

    def _teardown(self) -> None:
        self._timer.stop()
        self._stop_key_listener()
        if self._sct is not None:
            try:
                self._sct.close()
            except Exception:
                pass
            self._sct = None

    def stop(self) -> None:
        if self._finalized:
            return
        self._finalized = True
        self._teardown()
        if len(self._frames) < 2:
            self.cancelled.emit(NO_SCROLL)
            return
        # 스티칭은 워커 스레드에서 — UI 프리즈 방지 (F-3)
        Toast.show_text(f"이어붙이는 중… ({len(self._frames)}장)", duration_ms=2000)
        worker = _StitchWorker(self._frames)
        self._stitch_worker = worker
        worker.done.connect(self._on_stitch_done)
        worker.failed.connect(self._on_stitch_failed)
        worker.start()

    def _release_worker(self) -> None:
        # 신호는 스레드가 끝나기 직전에 온다. 끝나기 전에 놓으면 앱이 죽는다.
        worker, self._stitch_worker = self._stitch_worker, None
        release(worker)

    def _on_stitch_done(self, qimg: QImage, complete: bool) -> None:
        self._release_worker()
        self.finished.emit(qimg, complete, self._hit_limit)

    def _on_stitch_failed(self) -> None:
        self._release_worker()
        self.cancelled.emit(NOT_JOINED)

    def cancel(self) -> None:
        # 스티칭 중 취소(주로 quit 경로): 시그널을 끊고 다음 장에서 멈추게 한다.
        # 그래도 끝나지 않으면 release가 붙잡아 두어 "QThread destroyed while running"을 막는다.
        worker = self._stitch_worker
        if worker is not None:
            self._stitch_worker = None
            for sig in (worker.done, worker.failed):
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass
            worker.requestInterruption()
            release(worker)
            self.cancelled.emit("스크롤 캡처 취소됨")
            return
        if self._finalized:
            return
        self._finalized = True
        self._teardown()
        self.cancelled.emit("스크롤 캡처 취소됨")

    def _tick(self) -> None:
        if self._finalized:
            return
        new_frame = self._grab_frame()
        if new_frame is None:
            return
        if self._frames:
            last = self._frames[-1]
            diff_score = self._diff_score(last, new_frame)
            if diff_score < MIN_DIFF_TO_KEEP and not self._sparse_scroll(last, new_frame):
                self._idle_count += 1
                # 첫 스크롤 전에는 안내를 읽는 중일 수 있으므로 오래 기다린다.
                scrolled = len(self._frames) > 1
                if self._idle_count >= (IDLE_FRAMES_TO_STOP if scrolled else WAIT_FOR_SCROLL_FRAMES):
                    self.stop()
                return
            self._idle_count = 0
        if len(self._frames) >= MAX_FRAMES:
            # 새 화면이 더 있는데 담지 못한다. 마침 한도에서 스크롤이 끝난 것은 위에서 정상으로 끝난다.
            self._hit_limit = True
            self.stop()
            return
        self._frames.append(new_frame)
        self.progress.emit(len(self._frames))

    def _grab_frame(self) -> Optional[Image.Image]:
        if self._sct is None:
            return None
        try:
            shot = self._sct.grab(self._mss_region)
        except Exception:
            return None
        return Image.frombytes("RGB", (shot.width, shot.height), shot.rgb)

    @staticmethod
    def _diff_score(a: Image.Image, b: Image.Image) -> float:
        if a.size != b.size:
            return 999.0
        return ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean[0]

    @staticmethod
    def _sparse_scroll(a: Image.Image, b: Image.Image) -> bool:
        """여백이 대부분인 화면이 움직였는지. 깜빡이는 커서나 시계, 한자리의 광고, 오른쪽 스크롤 막대는 세지 않는다."""
        changed = np.asarray(ImageChops.difference(a, b).convert("L"))[:, :-SCROLLBAR_PX] > EDGE_THRESHOLD
        return (np.count_nonzero(changed.any(axis=1)) >= MOVED_ROWS_TO_KEEP * changed.shape[0]
                and np.count_nonzero(changed.any(axis=0)) > SCROLLBAR_PX
                and not changed_in_place(a, b))

    @staticmethod
    def _pil_to_qimage(img: Image.Image) -> QImage:
        rgba = img.convert("RGBA")
        data = rgba.tobytes("raw", "BGRA")
        qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format_RGB32)
        return qimg.copy()
