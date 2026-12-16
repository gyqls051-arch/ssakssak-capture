"""ffmpeg subprocess 기반 화면 녹화 (MP4 / GIF).

설계 원칙
- ffmpeg에 'q' 를 stdin으로 보내서 graceful stop (윈도우는 SIGINT 안 통함)
- stop()의 wait()는 별도 데몬 스레드에서 실행 → UI 블록 0
- stderr는 DEVNULL (장시간 녹화 시 64KB 파이프 풀 방지)
  실패 진단용 마지막 stderr는 ffmpeg가 -report 안 쓰는 한 못 잡지만, return code로 분기
- MP4: gdigrab → 자동 감지된 인코더 (nvenc/qsv/amf → SW 폴백 h264_mf/libopenh264/mpeg4).
  시작 직후(2초 내) ffmpeg가 죽으면 인코더 초기화 실패로 보고
  다음 우선순위 인코더로 자동 재시도 (HW 오탐지·MF 불안정 환경 커버).
- GIF: 일단 MP4로 녹화 → stop 시 별도 QThread에서 2-pass palettegen으로 변환

파일을 지우는 규칙
- 원본 영상은 GIF가 끝까지 열리는 것을 확인한 뒤에만 지운다. 실패 · 취소 · 종료하면 남긴다.
- 이름에 rec_tmp_ 가 든 .gif · .palette.png · .part 는 원본에서 다시 만들 수 있는 중간 파일이다.
  영상(.mp4)은 rec_tmp_ 여도 지우지 않고 다음 실행 때 저장 폴더로 옮겨 알린다.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from .capture_storage import captures_dir
from .coords import logical_to_physical_rect, screen_physical_geometry
from .ffmpeg_runtime import available_encoders, encoder_args, find_ffmpeg
from .logging_setup import get_logger
from .win_job import assign_pid as _job_assign_pid


log = get_logger("recording")


GIF_FPS = 12
GIF_SCALE_WIDTH = 720
RECORDING_FPS = 30
TEMP_PREFIX = "rec_tmp_"
STOP_TIMEOUT_S = 30


def _ascii_workspace_if_needed(target_dir: Path) -> Optional[Path]:
    """target_dir이 비-ASCII 경로면 ffmpeg가 못 다룸 → 영문 임시 작업 폴더 반환.
    ASCII 경로면 None (그대로 사용)."""
    if str(target_dir).isascii():
        return None
    ws = _workspace()
    ws.mkdir(parents=True, exist_ok=True)
    return ws


@dataclass(frozen=True)
class RecordRegion:
    x: int
    y: int
    width: int
    height: int

    @classmethod
    def from_qrect(cls, rect, screen=None) -> "RecordRegion":
        """논리 좌표의 선택 영역 → 물리 픽셀. 배율이 다른 보조 모니터도 맞게 바꾼다."""
        if screen is None:
            screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
        phys = logical_to_physical_rect(rect, screen)
        if screen is not None:
            # 반올림으로 화면 밖 1px이 되면 ffmpeg가 시작하지 못한다.
            phys = phys.intersected(screen_physical_geometry(screen))
        w, h = max(2, phys.width()), max(2, phys.height())
        return cls(x=phys.x(), y=phys.y(), width=w - w % 2, height=h - h % 2)


def _creation_flags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _recording_is_readable(path: Optional[Path]) -> bool:
    """Decode one tiny frame before reporting completion (runs on the stop worker)."""
    ffmpeg = find_ffmpeg()
    if path is None or not path.is_file() or not path.stat().st_size or not ffmpeg:
        return False
    try:
        result = subprocess.run(
            [str(ffmpeg), "-v", "error", "-xerror", "-nostdin", "-i", str(path),
             "-map", "0:v:0", "-frames:v", "1", "-vf", "scale=2:2", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=10, creationflags=_creation_flags(),
        )
        return result.returncode == 0 and len(result.stdout) == 4
    except (OSError, subprocess.TimeoutExpired):
        return False


def _timestamped(kind: str, ext: str, base: Optional[Path] = None) -> Path:
    if base is None:
        base = captures_dir()
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = base / f"{stamp}_{kind}.{ext}"
    counter = 1
    while path.exists():
        path = base / f"{stamp}_{kind}_{counter}.{ext}"
        counter += 1
    return path


def _safe_move(src: Path, dst: Path) -> None:
    """dst가 온전히 만들어진 뒤에만 src를 없앤다. 실패하면 OSError, src는 그대로."""
    try:
        os.replace(src, dst)
        return
    except OSError:
        pass  # 다른 드라이브면 복사한다
    part = dst.with_name(f"{TEMP_PREFIX}{dst.name}.part")
    try:
        shutil.copyfile(src, part)
        if part.stat().st_size != src.stat().st_size:
            raise OSError("incomplete copy")
        os.replace(part, dst)
    except OSError:
        _discard(part)
        raise
    _discard(src)


def _discard(path: Path) -> None:
    """중간 파일이나, 온전한 사본이 확인된 파일만 넘긴다."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _is_writable(folder: Path) -> bool:
    # tempfile은 쓰기가 막힌 폴더에서 이름을 바꿔 가며 끝없이 다시 시도한다(Windows).
    probe = folder / f"{TEMP_PREFIX}{uuid.uuid4().hex}.part"
    try:
        with probe.open("xb") as f:
            f.write(b"0")
        return True
    except OSError:
        return False
    finally:
        _discard(probe)


def _workspace() -> Path:
    return Path(tempfile.gettempdir()) / "ssakkimchi_recording"


def find_leftovers() -> list[Path]:
    """지난 실행이 남긴 영상 목록. 중간 파일은 치운다. 녹화를 시작하기 전에 부른다.

    저장 폴더에서는 rec_tmp_ 파일만 본다 — 나머지는 이미 사용자 파일이다.
    작업 폴더(%TEMP%)의 영상은 저장 폴더로 옮기지 못한 것이므로 모두 본다."""
    workspace = _workspace()
    bases = [workspace]
    try:
        bases.append(captures_dir())
    except OSError:
        log.warning("captures folder unavailable at startup")
    found: list[Path] = []
    for base in bases:
        try:
            for pattern in ("gif", "palette.png", "part"):
                for path in base.glob(f"*{TEMP_PREFIX}*.{pattern}"):
                    _discard(path)
            found += base.glob(f"*{TEMP_PREFIX}*.mp4")
            if base == workspace:
                found += [p for ext in ("mp4", "gif") for p in base.glob(f"*_record*.{ext}")]
        except OSError:
            log.exception("looking for leftover recordings failed")
    return list(dict.fromkeys(found))


def recover_leftovers(files: list[Path]) -> list[Path]:
    """남은 영상을 저장 폴더로 옮기고 새 위치를 돌려준다. 옮기지 못한 것은 그 자리에 둔다."""
    recovered: list[Path] = []
    for src in files:
        try:
            if src.stat().st_size == 0:
                _discard(src)
                continue
            damaged = find_ffmpeg() is not None and not _recording_is_readable(src)
            dst = _timestamped("record_damaged" if damaged else "record_recovered", src.suffix[1:])
            _safe_move(src, dst)
            recovered.append(dst)
        except OSError:
            log.exception("recovering %s failed", src)
    return recovered


class _GifConvertWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, ffmpeg: str, src_mp4: Path, dst_gif: Path) -> None:
        super().__init__()
        self._ffmpeg = ffmpeg
        self._src = src_mp4
        self._dst = dst_gif
        self._current_proc: Optional[subprocess.Popen] = None
        self._cancelled = False

    def _run_ffmpeg(self, args: list[str]) -> int:
        """Popen으로 띄워서 Job에 붙이고 wait. cancel 시 외부에서 kill 가능."""
        if self._cancelled:
            return -1
        p = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_creation_flags(),
        )
        _job_assign_pid(p.pid)
        self._current_proc = p
        if self._cancelled:  # 띄우는 사이에 취소됐다
            p.kill()
        try:
            return p.wait()
        finally:
            self._current_proc = None

    def cancel(self) -> None:
        """외부에서 호출. 현재 실행 중인 ffmpeg subprocess 즉시 kill."""
        self._cancelled = True
        proc = self._current_proc
        if proc is not None:
            try:
                proc.kill()
            except OSError:
                pass

    def _opens_to_the_end(self, gif: Path) -> bool:
        """GIF가 끝 표시까지 쓰였고 모든 장이 오류 없이 풀리는지."""
        try:
            with gif.open("rb") as f:
                if f.read(4) != b"GIF8":
                    return False
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b";":
                    return False
        except OSError:
            return False
        return self._run_ffmpeg(
            [self._ffmpeg, "-v", "error", "-xerror", "-nostdin", "-i", str(gif), "-f", "null", "-"]
        ) == 0

    def run(self) -> None:
        """원본은 여기서 지우지 않는다. done을 받은 쪽이 결과를 옮긴 뒤 정리한다."""
        palette_png = self._src.with_suffix(".palette.png")
        part = self._src.with_suffix(".gif")
        error = ""
        try:
            error = self._convert(palette_png, part)
            if not error and not self._cancelled:
                os.replace(part, self._dst)
        except Exception as exc:
            log.exception("gif conversion failed")
            error = f"GIF 변환 예외: {exc}"
        _discard(palette_png)
        _discard(part)
        if self._cancelled:
            return
        if error:
            self.failed.emit(error)
        else:
            self.done.emit(self._dst)

    def _convert(self, palette_png: Path, part: Path) -> str:
        """part에 GIF를 만든다. 실패 이유 또는 빈 문자열."""
        scale = f"fps={GIF_FPS},scale={GIF_SCALE_WIDTH}:-1:flags=lanczos"
        rc = self._run_ffmpeg([
            self._ffmpeg, "-nostdin", "-y", "-i", str(self._src),
            "-vf", f"{scale},palettegen=stats_mode=full", str(palette_png),
        ])
        if self._cancelled:
            return ""
        if rc != 0 or not palette_png.exists():
            return "팔레트 생성 실패"
        rc = self._run_ffmpeg([
            self._ffmpeg, "-nostdin", "-y", "-i", str(self._src), "-i", str(palette_png),
            "-lavfi", f"{scale}[x];[x][1:v]paletteuse=dither=floyd_steinberg", str(part),
        ])
        if self._cancelled:
            return ""
        if rc != 0:
            return "GIF 인코딩 실패"
        if not self._opens_to_the_end(part):
            return "만든 GIF가 열리지 않음"
        return ""


class RecordingController(QObject):
    """단일 녹화 세션 관리. 동시 녹화 금지.

    - started: ffmpeg가 떴을 때
    - progress(int): 1초마다 elapsed 초
    - finished(path, kind): 최종 파일 저장 완료. kind는 'mp4' 또는 'gif'
    - failed(message, kept): 어느 단계에서든 실패. kept는 남긴 영상의 위치 또는 None
    - recovered(paths): 지난 실행이 남긴 영상을 저장 폴더로 옮김
    """

    started = Signal()
    progress = Signal(int)
    finished = Signal(object, str)
    failed = Signal(str, object)
    recovered = Signal(object)
    _async_done = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self._proc: Optional[subprocess.Popen] = None
        self._stopping = False
        self._mode = "mp4"
        self._region: Optional[RecordRegion] = None
        self._encoder = ""
        self._encoders: list[str] = []
        self._mp4_path: Optional[Path] = None
        self._gif_path: Optional[Path] = None
        self._final_dir: Optional[Path] = None
        self._gif_worker: Optional[_GifConvertWorker] = None
        self._elapsed = 0
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)
        self._async_done.connect(self._on_async_stop_complete)

    def recover_leftovers(self) -> None:
        """앱 시작 시 한 번. 목록은 지금 만들고, 확인과 이동은 뒤에서 한다."""
        files = find_leftovers()
        if not files:
            return

        def _run() -> None:
            paths = recover_leftovers(files)
            if paths:
                self.recovered.emit(paths)

        threading.Thread(target=_run, name="recover-recordings", daemon=True).start()

    def is_active(self) -> bool:
        return self._proc is not None or self._gif_worker is not None or self._stopping

    def is_saving(self) -> bool:
        """정지한 뒤 파일을 마무리하거나 GIF로 바꾸는 중인지."""
        return self._stopping or self._gif_worker is not None

    def start(self, region: RecordRegion, mode: str = "mp4") -> Optional[str]:
        if self.is_active():
            return "이미 녹화 중"
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            return "ffmpeg.exe를 찾지 못함\n(~/.ssakkimchi/bin/ffmpeg.exe 에 두거나 PATH 등록)"
        # 사용 가능한 인코더 전부를 후보 큐로 — 첫 후보가 시작 직후 죽으면
        # _on_tick이 다음 후보로 자동 재시도한다.
        self._encoders = list(available_encoders()) or ["mpeg4"]
        self._mode = mode
        self._region = region

        try:
            target_dir = captures_dir()
        except OSError:
            return "녹화를 저장할 폴더를 만들 수 없습니다"
        if not _is_writable(target_dir):
            # 다 녹화한 뒤에 알게 되지 않도록 먼저 확인한다.
            return f"저장 폴더에 쓸 수 없습니다 · 권한과 남은 용량을 확인해 주세요\n{target_dir}"
        workspace = _ascii_workspace_if_needed(target_dir)
        work_base = workspace if workspace is not None else target_dir
        self._final_dir = target_dir if workspace is not None else None
        if mode == "gif":
            self._mp4_path = _timestamped(f"{TEMP_PREFIX}gif", "mp4", base=work_base)
            self._gif_path = _timestamped("record", "gif", base=work_base)
        else:
            self._mp4_path = _timestamped("record", "mp4", base=work_base)
            self._gif_path = None

        err = self._launch(ffmpeg, self._encoders.pop(0))
        if err is not None:
            return err

        self._elapsed = 0
        self._tick.start()
        self.started.emit()
        return None

    def _launch(self, ffmpeg: str, encoder: str) -> Optional[str]:
        """지정 인코더로 ffmpeg 기동. 실패 메시지 또는 None."""
        region = self._region
        self._encoder = encoder
        cmd: list[str] = [
            ffmpeg,
            "-hide_banner",
            "-loglevel", "error",
            "-f", "gdigrab",
            "-framerate", str(RECORDING_FPS),
            "-offset_x", str(region.x),
            "-offset_y", str(region.y),
            "-video_size", f"{region.width}x{region.height}",
            "-draw_mouse", "1",
            "-i", "desktop",
            *encoder_args(encoder),
            "-r", str(RECORDING_FPS),
            "-g", str(RECORDING_FPS * 2),
            # +faststart 금지: 정지할 때 파일 전체를 다시 써서, 크거나 느린 디스크에서는
            # 정지 제한 시간을 넘겨 파일이 깨진다 (2.6GB 실측: 22초 → 빼면 0.4초).
            "-y",
            str(self._mp4_path),
        ]

        log.info("starting recording: mode=%s, region=%dx%d at (%d,%d), encoder=%s, output=%s",
                 self._mode, region.width, region.height, region.x, region.y,
                 encoder, self._mp4_path)
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_creation_flags(),
            )
        except OSError as exc:
            self._proc = None
            log.exception("ffmpeg Popen failed")
            return f"ffmpeg 실행 실패: {exc}"

        _job_assign_pid(self._proc.pid)
        return None

    def _on_tick(self) -> None:
        if self._proc is None or self._stopping:
            return
        if self._proc.poll() is not None:
            rc = self._proc.returncode
            self._proc = None
            log.error("ffmpeg died unexpectedly (rc=%s, encoder=%s)", rc, self._encoder)
            # 시작 직후 사망 = 인코더 초기화 실패 가능성 → 남은 후보로 자동 재시도.
            # 중반 사망은 재시도해도 기존 내용이 사라지므로 그냥 실패 처리.
            if self._elapsed < 2 and self._encoders:
                ffmpeg = find_ffmpeg()
                if ffmpeg and self._mp4_path is not None:
                    try:
                        self._mp4_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    nxt = self._encoders.pop(0)
                    log.info("retrying with fallback encoder: %s", nxt)
                    if self._launch(ffmpeg, nxt) is None:
                        return
            self._tick.stop()
            self._fail(f"녹화가 비정상 종료됨 (rc={rc}, 인코더={self._encoder})")
            return
        self._elapsed += 1
        self.progress.emit(self._elapsed)

    def stop(self) -> None:
        """비차단 graceful stop. wait()는 데몬 스레드로.

        UI 스레드는 즉시 반환. 완료되면 _async_done 시그널이
        UI 스레드로 큐잉돼 _on_async_stop_complete가 후처리.
        """
        if self._proc is None or self._stopping:
            return
        proc = self._proc
        self._stopping = True
        self._tick.stop()

        def _wait_then_signal() -> None:
            try:
                if proc.stdin is not None:
                    try:
                        proc.stdin.write(b"q")
                        proc.stdin.flush()
                    except (OSError, ValueError):
                        pass
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                try:
                    proc.wait(timeout=STOP_TIMEOUT_S)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                ok = (proc.returncode == 0) and _recording_is_readable(self._mp4_path)
            except Exception:
                ok = False
            self._async_done.emit(ok)

        threading.Thread(target=_wait_then_signal, daemon=True).start()

    def _on_async_stop_complete(self, ok: bool) -> None:
        self._proc = None
        self._stopping = False
        if not ok:
            self._fail("녹화를 끝까지 저장하지 못했습니다 · 영상이 열리지 않을 수 있습니다")
            return
        self._after_ffmpeg_stop()

    def cancel(self) -> None:
        """앱이 바로 꺼질 때: 녹화나 변환을 멈추고 영상은 남긴다.

        저장 폴더로 옮기지 못한 영상은 다음 실행 때 recover_leftovers()가 옮기고 알린다."""
        proc, self._proc = self._proc, None
        self._tick.stop()
        if proc is not None and not self._stopping:
            try:
                # 강제로 끝내면 영상이 열리지 않으므로 먼저 정상 종료를 시킨다.
                proc.communicate(b"q", timeout=5)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        elif proc is not None:
            try:
                proc.wait(timeout=5)  # stop()이 이미 마무리를 시켰다
            except subprocess.TimeoutExpired:
                pass
        worker, self._gif_worker = self._gif_worker, None
        if worker is not None:
            worker.cancel()  # ffmpeg를 끝내므로 곧 돌아온다
            worker.wait()

    def _move_to_final(self, src: Path, ext: str) -> Path:
        """작업 파일을 저장 폴더의 최종 이름으로 옮긴다. 옮기지 못하면 src를 그대로 돌려준다."""
        if self._final_dir is None and TEMP_PREFIX not in src.name:
            return src
        dst = _timestamped("record", ext, base=self._final_dir or src.parent)
        try:
            _safe_move(src, dst)
            return dst
        except OSError:
            log.exception("moving the recording to the captures folder failed")
            return src

    def _fail(self, message: str) -> None:
        """실패를 알린다. 녹화한 영상이 있으면 저장 폴더에 남기고 위치를 함께 보낸다."""
        src, kept = self._mp4_path, None
        try:
            if src is not None and src.exists():
                if src.stat().st_size:
                    kept = self._move_to_final(src, "mp4")
                else:
                    _discard(src)
        except OSError:
            kept = src
        self._mp4_path = self._gif_path = self._final_dir = None
        self.failed.emit(message, kept)

    def _after_ffmpeg_stop(self) -> None:
        if self._mp4_path is None or not self._mp4_path.exists():
            self._fail("녹화 파일이 생성되지 않음")
            return

        if self._mode == "gif":
            ffmpeg = find_ffmpeg()
            if not ffmpeg or self._gif_path is None:
                self._fail("GIF 변환 ffmpeg 없음")
                return
            worker = _GifConvertWorker(ffmpeg, self._mp4_path, self._gif_path)
            worker.done.connect(self._on_gif_done)
            worker.failed.connect(self._on_gif_failed)
            worker.finished.connect(worker.deleteLater)
            self._gif_worker = worker
            worker.start()
        else:
            path = self._move_to_final(self._mp4_path, "mp4")
            self._mp4_path = None
            self._final_dir = None
            self.finished.emit(path, "mp4")

    def _release_worker(self) -> None:
        # 신호는 스레드가 끝나기 직전에 온다. 끝나기 전에 놓으면 앱이 죽는다.
        if self._gif_worker is not None:
            self._gif_worker.wait()
        self._gif_worker = None

    def _on_gif_done(self, path) -> None:
        self._release_worker()
        source = self._mp4_path
        final = self._move_to_final(Path(path), "gif")
        # 확인을 마친 GIF가 제자리에 있을 때만 원본을 정리한다.
        if source is not None and final.is_file() and final.stat().st_size:
            _discard(source)
        self._mp4_path = self._gif_path = self._final_dir = None
        self.finished.emit(final, "gif")

    def _on_gif_failed(self, message: str) -> None:
        self._release_worker()
        self._fail(f"GIF로 바꾸지 못했습니다 ({message})")
