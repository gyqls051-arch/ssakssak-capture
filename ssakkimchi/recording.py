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
- 지울 수 있는 것은 recording_journal에 적힌 중간 파일(palette · gif · part)뿐이다. 이름만 보고 지우지 않는다.
- 원본 영상은 원본과 GIF가 모두 끝까지 읽히고, GIF가 저장 폴더에 놓인 뒤에만 지운다.
  조금이라도 다르면 GIF와 원본을 함께 남긴다.
- 있는 파일 위에 덮어쓰지 않는다. 이름이 겹치면 다음 번호를 쓴다.
"""
from __future__ import annotations

import itertools
import os
import shutil
import struct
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
from .ffmpeg_runtime import available_encoders, crash_safe_args, encoder_args, find_ffmpeg
from .logging_setup import get_logger
from . import recording_journal as journal
from .recording_journal import TEMP_PREFIX, Session
from .threads import release
from .win_job import assign_pid as _job_assign_pid


log = get_logger("recording")


GIF_FPS = 12
GIF_SCALE_WIDTH = 720
RECORDING_FPS = 30
STOP_TIMEOUT_S = 30
CHECK_TIMEOUT_S = 300
WORKER_STOP_MS = 3000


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


def _mp4_seconds(path: Path) -> float:
    """정상으로 마무리된 MP4의 길이. 잘렸거나, 도중에 끊겼거나, 알 수 없으면 0."""
    seconds = 0.0
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            at = 0
            while at < size:
                f.seek(at)
                head = f.read(16)
                if len(head) < 8:
                    return 0.0
                length, kind = struct.unpack(">I4s", head[:8])
                if length == 1 and len(head) == 16:
                    length = struct.unpack(">Q", head[8:])[0]
                elif length == 0:
                    length = size - at
                if length < 8 or at + length > size or kind == b"moof":
                    return 0.0  # 파일 끝을 넘는 상자 = 잘림, moof = 마무리하지 못한 녹화
                if kind == b"moov":
                    f.seek(at + 8)
                    body = f.read(min(length - 8, 256))
                    i = body.find(b"mvhd") + 4
                    if i < 4:
                        return 0.0
                    fmt, skip = (">IQ", 20) if body[i] == 1 else (">II", 12)
                    scale, ticks = struct.unpack_from(fmt, body, i + skip)
                    seconds = ticks / scale if scale else 0.0
                at += length
    except (OSError, struct.error, IndexError):
        return 0.0
    return seconds


def _progress_seconds(output: bytes) -> float:
    """ffmpeg -progress 출력에서 마지막으로 처리한 시각."""
    seconds = 0.0
    for line in output.splitlines():
        key, _, value = line.partition(b"=")
        if key == b"out_time_us" and value.strip().isdigit():
            seconds = int(value) / 1_000_000
    return seconds


def _same_length(a: float, b: float) -> bool:
    return a > 0 and b > 0 and abs(a - b) <= 0.25


def _video_state(path: Path) -> str:
    """whole: 끝까지 읽힘 · partial: 앞부분만 읽히거나 확인하지 못함 · damaged: 열리지 않음"""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return "partial"
    if not _recording_is_readable(path):
        return "damaged"
    expected = _mp4_seconds(path)
    whole = expected and _same_length(expected, _readable_seconds(path))
    return "whole" if whole else "partial"


def _run_check(*args: str) -> Optional[bytes]:
    """번들 ffmpeg를 돌려 출력을 돌려준다. 오류가 하나라도 있으면 None."""
    try:
        result = subprocess.run(
            [str(find_ffmpeg()), "-v", "error", "-xerror", "-nostdin", "-progress", "pipe:1", *args],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=CHECK_TIMEOUT_S, creationflags=_creation_flags(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def _readable_seconds(path: Path) -> float:
    """오류 없이 끝까지 풀었을 때의 길이. 도중에 오류가 나면 0."""
    out = _run_check("-i", str(path), "-map", "0:v:0", "-f", "null", "-")
    return _progress_seconds(out) if out else 0.0


def _repack(src: Path, session: Session) -> Optional[Path]:
    """강제 종료된 녹화를 화질 그대로 보통 MP4로 다시 묶는다. 길이가 원본과 같을 때만 새 파일을 돌려준다.

    조각으로 끝난 MP4는 ffmpeg에서는 다 열리지만 Windows 앱은 첫 1초만 보여 준다 (2026-12-16 실측)."""
    seconds = _readable_seconds(src)
    if not seconds:
        return None
    out = session.temp(src.parent, "repack.mp4")
    if _run_check("-y", "-i", str(src), "-map", "0:v:0", "-c", "copy", str(out)) is not None:
        if _same_length(_mp4_seconds(out), seconds) and _same_length(_readable_seconds(out), seconds):
            return out
    _discard(out)
    return None


def _names(kind: str, ext: str, folder: Path):
    stem = f"{datetime.now():%Y-%m-%d_%H-%M-%S}_{kind}"
    yield folder / f"{stem}.{ext}"
    for counter in itertools.count(1):
        yield folder / f"{stem}_{counter}.{ext}"


def _reserve(kind: str, ext: str, folder: Path) -> Path:
    """빈 파일을 만들어 이름을 차지한다. 이미 있는 파일은 건드리지 않는다."""
    for path in _names(kind, ext, folder):
        try:
            path.open("xb").close()
            return path
        except FileExistsError:
            continue


def _place(src: Path, kind: str, folder: Path, session: Session) -> Path:
    """src를 folder의 새 이름으로 옮긴다. 있는 파일을 덮어쓰지 않는다. 실패하면 OSError, src는 그대로."""
    def rename(source: Path) -> Path:
        for dst in _names(kind, src.suffix[1:], folder):
            try:
                os.rename(source, dst)  # Windows에서는 dst가 있으면 실패한다 (os.replace는 덮어쓴다)
                return dst
            except FileExistsError:
                continue

    try:
        return rename(src)
    except OSError:
        if src.parent == folder:
            raise
    # 다른 드라이브면 복사한다. 온전히 만들어진 뒤에만 src를 없앤다.
    part = session.temp(folder, "part")
    try:
        shutil.copyfile(src, part)
        if part.stat().st_size != src.stat().st_size:
            raise OSError("incomplete copy")
        dst = rename(part)
    except OSError:
        _discard(part)
        raise
    _discard(src)
    return dst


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


def recover_sessions(sessions: list[Session]) -> list[tuple[Path, str]]:
    """지난 실행이 남긴 영상을 저장 폴더에 두고 (위치, 상태)를 돌려준다. 옮기지 못하면 다음에 다시 한다."""
    kinds = {"whole": "record_recovered", "partial": "record_partial", "damaged": "record_damaged"}
    recovered: list[tuple[Path, str]] = []
    for session in sessions:
        for temp in session.temps:
            _discard(temp)
        waiting = []
        for src in session.files:
            try:
                if not src.exists():
                    if not src.parent.exists():
                        waiting.append(src)  # 뽑아 둔 드라이브일 수 있다
                    continue
                if src.stat().st_size == 0:
                    _discard(src)  # 녹화를 시작하며 만든 빈 파일
                    continue
                state = "whole" if src.suffix == ".gif" else _video_state(src)
                folder = captures_dir()
                repacked = _repack(src, session) if state == "partial" else None
                if repacked is not None:
                    # 새 파일이 제자리에 놓인 뒤에만 조각 파일을 지운다.
                    placed = _place(repacked, kinds["whole"], folder, session)
                    _discard(src)
                    recovered.append((placed, "whole"))
                    continue
                if src.parent == _workspace() or TEMP_PREFIX in src.name:
                    src = _place(src, kinds[state], folder, session)
                recovered.append((src, state))
            except OSError:
                log.exception("recovering %s failed", src)
                waiting.append(src)
        if waiting:
            session.files, session.temps = waiting, []
            journal.save(session)
        else:
            journal.drop(session)
    return recovered


class _GifConvertWorker(QThread):
    done = Signal(object, bool)  # (만든 GIF, 원본까지 온전하다고 확인했는지)
    failed = Signal(str)

    def __init__(self, ffmpeg: str, src_mp4: Path, palette_png: Path, gif: Path) -> None:
        super().__init__()
        self._ffmpeg = ffmpeg
        self._src = src_mp4
        self._palette = palette_png
        self._gif = gif
        self._current_proc: Optional[subprocess.Popen] = None
        self._cancelled = False
        self._limit_s = 600.0

    def _run_ffmpeg(self, args: list[str]) -> tuple[int, float]:
        """(종료 코드, 처리한 길이). 제한 시간을 넘기면 멈춘 것으로 보고 끝낸다. cancel 시 외부에서 kill."""
        if self._cancelled:
            return -1, 0.0
        p = subprocess.Popen(
            [self._ffmpeg, "-v", "error", "-nostdin", "-y", "-progress", "pipe:1", *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=_creation_flags(),
        )
        _job_assign_pid(p.pid)
        self._current_proc = p
        if self._cancelled:  # 띄우는 사이에 취소됐다
            p.kill()
        try:
            out, _ = p.communicate(timeout=self._limit_s)
            return p.returncode, _progress_seconds(out or b"")
        except subprocess.TimeoutExpired:
            log.error("ffmpeg did not finish in %.0f s", self._limit_s)
            p.kill()
            p.communicate(timeout=5)  # 완전히 끝나야 원본 파일을 옮길 수 있다
            return -1, 0.0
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

    def _opens_to_the_end(self, gif: Path, seconds: float) -> bool:
        """GIF가 끝 표시까지 쓰였고, 만든 길이만큼 오류 없이 풀리는지."""
        try:
            with gif.open("rb") as f:
                if f.read(4) != b"GIF8":
                    return False
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b";":
                    return False
        except OSError:
            return False
        rc, decoded = self._run_ffmpeg(["-xerror", "-i", str(gif), "-f", "null", "-"])
        return rc == 0 and _same_length(decoded, seconds)

    def run(self) -> None:
        """원본은 여기서 지우지 않는다. done을 받은 쪽이 결과를 옮긴 뒤 정리한다."""
        error, whole = "", False
        try:
            error, whole = self._convert()
        except Exception as exc:
            log.exception("gif conversion failed")
            error = f"GIF 변환 예외: {exc}"
        _discard(self._palette)
        if self._cancelled or error:
            _discard(self._gif)
        if self._cancelled:
            return
        if error:
            self.failed.emit(error)
        else:
            self.done.emit(self._gif, whole)

    def _convert(self) -> tuple[str, bool]:
        """(실패 이유 또는 빈 문자열, 원본이 온전한지)"""
        expected = _mp4_seconds(self._src)
        if expected:
            self._limit_s = 60 + 10 * expected  # 실측은 길이의 0.2배 안쪽
        scale = f"fps={GIF_FPS},scale={GIF_SCALE_WIDTH}:-1:flags=lanczos"
        rc, _ = self._run_ffmpeg([
            "-i", str(self._src), "-vf", f"{scale},palettegen=stats_mode=full", str(self._palette),
        ])
        if self._cancelled:
            return "", False
        if rc != 0 or not self._palette.exists():
            return "팔레트 생성 실패", False
        rc, seconds = self._run_ffmpeg([
            "-xerror", "-i", str(self._src), "-i", str(self._palette),
            "-lavfi", f"{scale}[x];[x][1:v]paletteuse=dither=floyd_steinberg", str(self._gif),
        ])
        if self._cancelled:
            return "", False
        if rc != 0:
            return "GIF 인코딩 실패", False
        if not self._opens_to_the_end(self._gif, seconds):
            return "만든 GIF가 끝까지 열리지 않음", False
        return "", _same_length(expected, seconds)


class RecordingController(QObject):
    """단일 녹화 세션 관리. 동시 녹화 금지.

    - started: ffmpeg가 떴을 때
    - progress(int): 1초마다 elapsed 초
    - finished(path, kind, kept): 최종 파일 저장 완료. kind는 'mp4' 또는 'gif'.
      kept는 온전한지 확신할 수 없어 함께 남긴 원본의 위치 또는 None
    - failed(message, kept): 어느 단계에서든 실패. kept는 남긴 영상의 위치 또는 None
    - recovered([(path, 상태)]): 지난 실행이 남긴 영상을 저장 폴더에 둠
    """

    started = Signal()
    progress = Signal(int)
    finished = Signal(object, str, object)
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
        self._session = Session()
        self._final_dir: Optional[Path] = None
        self._gif_worker: Optional[_GifConvertWorker] = None
        self._elapsed = 0
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)
        self._async_done.connect(self._on_async_stop_complete)

    def recover_leftovers(self) -> None:
        """앱 시작 시 한 번. 목록은 지금 읽고, 확인과 이동은 뒤에서 한다."""
        sessions = journal.load()
        if not sessions:
            return

        def _run() -> None:
            found = recover_sessions(sessions)
            if found:
                self.recovered.emit(found)

        threading.Thread(target=_run, name="recover-recordings", daemon=True).start()

    def is_active(self) -> bool:
        return self._proc is not None or self._gif_worker is not None or self._stopping

    def is_saving(self) -> bool:
        """정지한 뒤 파일을 마무리하거나 GIF로 바꾸는 중인지."""
        return self._stopping or self._gif_worker is not None

    def is_converting(self) -> bool:
        return self._gif_worker is not None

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
        try:
            self._open_session(mode, target_dir if workspace is None else workspace, target_dir)
        except OSError as exc:
            log.exception("creating the recording file failed")
            return f"녹화 파일을 만들 수 없습니다: {exc}"

        err = self._launch(ffmpeg, self._encoders.pop(0))
        if err is not None:
            _discard(self._mp4_path)  # 방금 만든 빈 파일
            self._close_session()
            return err

        self._elapsed = 0
        self._tick.start()
        self.started.emit()
        return None

    def _open_session(self, mode: str, work_dir: Path, final_dir: Path) -> None:
        """이번 녹화가 쓸 파일을 정하고, 도중에 꺼져도 다음 실행이 찾을 수 있게 적어 둔다."""
        self._mode, self._final_dir = mode, final_dir
        self._session = Session()
        kind = f"{TEMP_PREFIX}{self._session.id}" if mode == "gif" else "record"
        self._mp4_path = _reserve(kind, "mp4", work_dir)
        self._session.files = [self._mp4_path]
        journal.save(self._session)

    def _close_session(self, *left: Path) -> None:
        """결과를 사용자에게 넘겼다. 저장 폴더로 옮기지 못한 파일(left)은 다음 실행 때 다시 옮긴다."""
        waiting = [p for p in left if p.parent != self._final_dir or TEMP_PREFIX in p.name]
        if waiting:
            self._session.files, self._session.temps = waiting, []
            journal.save(self._session)
        else:
            journal.drop(self._session)
        self._mp4_path = self._final_dir = None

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
            *crash_safe_args(ffmpeg),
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

        남은 영상은 다음 실행 때 recover_leftovers()가 저장 폴더에 두고 알린다."""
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
            release(worker, WORKER_STOP_MS)

    def _move_to_final(self, src: Path) -> Path:
        """저장 폴더의 최종 이름으로 옮긴다. 옮기지 못하면 있는 자리에 두고 그 위치를 돌려준다."""
        for folder in dict.fromkeys((self._final_dir or src.parent, src.parent)):
            if src.parent == folder and TEMP_PREFIX not in src.name:
                return src
            try:
                return _place(src, "record", folder, self._session)
            except OSError:
                log.exception("moving the recording to %s failed", folder)
        return src

    def _fail(self, message: str) -> None:
        """실패를 알린다. 녹화한 영상이 있으면 저장 폴더에 남기고 위치를 함께 보낸다."""
        src, kept = self._mp4_path, None
        try:
            if src is not None and src.exists():
                if src.stat().st_size:
                    kept = self._move_to_final(src)
                else:
                    _discard(src)
        except OSError:
            kept = src
        self._close_session(*filter(None, [kept]))
        self.failed.emit(message, kept)

    def _after_ffmpeg_stop(self) -> None:
        if self._mp4_path is None or not self._mp4_path.exists():
            self._fail("녹화 파일이 생성되지 않음")
            return

        if self._mode == "gif":
            ffmpeg = find_ffmpeg()
            if not ffmpeg:
                self._fail("GIF 변환 ffmpeg 없음")
                return
            folder = self._mp4_path.parent
            worker = _GifConvertWorker(ffmpeg, self._mp4_path, self._session.temp(folder, "palette.png"),
                                       self._session.temp(folder, "gif"))
            worker.done.connect(self._on_gif_done)
            worker.failed.connect(self._on_gif_failed)
            self._gif_worker = worker
            worker.start()
        else:
            path = self._move_to_final(self._mp4_path)
            self._close_session(path)
            self.finished.emit(path, "mp4", None)

    def _release_worker(self) -> None:
        # 신호는 스레드가 끝나기 직전에 온다. 끝나기 전에 놓으면 앱이 죽는다.
        worker, self._gif_worker = self._gif_worker, None
        release(worker, WORKER_STOP_MS)

    def _on_gif_done(self, gif, whole: bool) -> None:
        self._release_worker()
        if self._mp4_path is None:
            return
        source, kept = self._mp4_path, None
        final = self._move_to_final(Path(gif))
        # 원본과 GIF를 모두 확인했고 GIF가 저장 폴더에 있을 때만 원본을 정리한다.
        if whole and final.parent == self._final_dir and final.is_file() and final.stat().st_size:
            _discard(source)
        else:
            log.warning("keeping the source video: whole=%s, gif=%s", whole, final)
            kept = self._move_to_final(source)
        self._close_session(*filter(None, [final, kept]))
        self.finished.emit(final, "gif", kept)

    def _on_gif_failed(self, message: str) -> None:
        self._release_worker()
        self._fail(f"GIF로 바꾸지 못했습니다 ({message})")
