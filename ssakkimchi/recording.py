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
- 지울 수 있는 것은 recording_journal에 적혀 있고 이름에 그 녹화의 고유 번호가 든 작업 파일뿐이다.
- 원본 영상은 지우기 바로 전에 최종 파일이 우리가 만든 바로 그 파일임을 내용으로 확인했을 때만 지운다
  (_open_if_ours). 조금이라도 불명확하면 원본을 남기고 위치를 알린다. 두 벌이 남는 것은 괜찮다.
  최종 이름으로 놓인 파일은 다시 지우지 않는다. 종료를 묻는 창이 떠 있는 동안에도 원본을 지우지 않는다.
- 옮길 때는 어디로 옮기는지 먼저 적는다. 도중에 꺼져도 잃거나 두 벌이 되지 않는다.
- 있는 파일 위에 덮어쓰지 않는다. 이름이 겹치면 다음 번호를 쓴다.
"""
from __future__ import annotations

import _winapi
import hashlib
import itertools
import msvcrt
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Optional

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
START_CHECK_MS = 100
HARDWARE_ENCODERS = ("h264_nvenc", "h264_qsv", "h264_amf")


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
    return bool(_shows_a_frame(path))


def _shows_a_frame(path: Optional[Path]) -> Optional[bool]:
    """첫 장면이 풀리는지. ffmpeg를 돌리지 못해 알 수 없으면 None."""
    ffmpeg = find_ffmpeg()
    if path is None or not path.is_file() or not path.stat().st_size:
        return False
    if not ffmpeg:
        return None
    try:
        result = subprocess.run(
            [str(ffmpeg), "-v", "error", "-xerror", "-nostdin", "-i", str(path),
             "-map", "0:v:0", "-frames:v", "1", "-vf", "scale=2:2", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=10, creationflags=_creation_flags(),
        )
        return result.returncode == 0 and len(result.stdout) == 4
    except (OSError, subprocess.TimeoutExpired):
        return None


def _has_no_video(path: Path) -> bool:
    """비었거나 머리 부분만 있는 MP4인지 (인코더가 첫 장면을 쓰기 전에 꺼진 것). 조금이라도 모르는 내용이면 False."""
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            at = 0
            while at < size:
                f.seek(at)
                head = f.read(8)
                if len(head) < 8:
                    return False
                length, kind = struct.unpack(">I4s", head)
                if length < 8 or at + length > size:
                    return False
                empty = length == 8 or (kind in (b"free", b"skip") and length <= 1024)
                if kind not in (b"ftyp", b"moov") and not (empty and kind in (b"free", b"skip", b"wide", b"mdat")):
                    return False
                at += length
    except OSError:
        return False
    return True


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


def _encoder_works(ffmpeg: str, encoder: str) -> bool:
    """이 PC에서 인코더가 실제로 열리는지. ffmpeg 목록에는 그래픽 카드가 없어도 이름이 나온다. 모르면 True."""
    try:
        proc = subprocess.Popen(
            [ffmpeg, "-v", "quiet", "-nostdin", "-f", "lavfi", "-i", "color=black:s=640x360:r=30",
             "-frames:v", "5", *encoder_args(encoder), "-f", "null", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=_creation_flags(),
        )
    except OSError:
        return True
    _job_assign_pid(proc.pid)
    try:
        return proc.wait(timeout=10) == 0
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return True


def _same_length(a: float, b: float) -> bool:
    return a > 0 and b > 0 and abs(a - b) <= 0.25


def _video_state(path: Path) -> str:
    """whole: 끝까지 읽힘 · partial: 앞부분만 읽히거나 확인하지 못함 · damaged: 열리지 않음"""
    opens = _shows_a_frame(path)
    if not opens:
        return "partial" if opens is None else "damaged"
    expected = _mp4_seconds(path)
    whole = expected and _same_length(expected, _readable_seconds(path))
    return "whole" if whole else "partial"


def _check_limit(path: Path) -> float:
    """확인이 멈춘 것으로 볼 시간. 몇 시간짜리 녹화는 5분 안에 다 읽지 못하므로 크기만큼 늘린다."""
    try:
        return max(CHECK_TIMEOUT_S, path.stat().st_size / 1_000_000)
    except OSError:
        return CHECK_TIMEOUT_S


def _run_check(*args: str) -> Optional[bytes]:
    """번들 ffmpeg를 돌려 출력을 돌려준다. 오류가 하나라도 있으면 None."""
    try:
        proc = subprocess.Popen(
            [str(find_ffmpeg()), "-v", "error", "-xerror", "-nostdin", "-progress", "pipe:1", *args],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=_creation_flags(),
        )
    except OSError:
        return None
    # 앱이 꺼지면 함께 끝나야 다음 실행이 같은 파일을 다시 묶을 때 겹치지 않는다.
    _job_assign_pid(proc.pid)
    try:
        out, _ = proc.communicate(timeout=_check_limit(Path(args[args.index("-i") + 1])))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        return None
    return out if proc.returncode == 0 else None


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


def _gif_is_closed(path: Path) -> bool:
    """GIF가 끝 표시까지 쓰였는지. 잘린 GIF도 오류 없이 풀리는 일이 있어 따로 본다."""
    try:
        with path.open("rb") as f:
            if f.read(4) != b"GIF8":
                return False
            f.seek(-1, os.SEEK_END)
            return f.read(1) == b";"
    except OSError:
        return False


def _gif_state(path: Path, seconds: float = 0.0) -> str:
    """_video_state와 같은 뜻. seconds는 같은 녹화의 원본 길이(모르면 0)."""
    if not find_ffmpeg():
        return "partial"
    if not _recording_is_readable(path):
        return "damaged"
    length = _readable_seconds(path) if _gif_is_closed(path) else 0.0
    return "whole" if length and (not seconds or _same_length(length, seconds)) else "partial"


def _digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _open_if_ours(path: Path, digest: str) -> Optional[BinaryIO]:
    """path의 내용이 digest와 같으면 열린 파일을, 아니거나 확인할 수 없으면 None을 돌려준다.

    닫을 때까지 다른 프로그램은 읽기만 할 수 있다. 확인한 뒤 원본을 지우기 전에 바뀔 틈이 없다."""
    for _ in range(3):
        try:
            # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING
            handle = _winapi.CreateFile(str(path), 0x80000000, 1, 0, 3, 0, 0)
            break
        except FileNotFoundError:
            return None
        except OSError:
            time.sleep(0.2)  # 백신 등이 잠깐 잡고 있다
    else:
        return None
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except OSError:
        _winapi.CloseHandle(handle)
        return None
    f = os.fdopen(fd, "rb")
    try:
        if digest and hashlib.file_digest(f, "sha256").hexdigest() == digest:
            return f
    except OSError:
        pass
    f.close()
    return None


def _discard_original(original: Path, final: Path, digest: str) -> bool:
    """final이 우리가 만든 그 파일일 때만 original을 지운다. 확인하지 못하면 그대로 두고 False."""
    proof = _open_if_ours(final, digest)
    if proof is None:
        log.warning("keeping %s: %s is not the file we made", original, final)
        return False
    with proof:
        _discard(original)
    return True


def _names(session: Session, kind: str, ext: str, folder: Path):
    """녹화를 시작한 시각으로 만든 이름. 1.0.7 이하는 같은 시각의 이름에 덮어쓰므로 꼬리를 붙인다."""
    stem = f"{session.started:%Y-%m-%d_%H-%M-%S}_{kind}_{session.id[:6]}"
    yield folder / f"{stem}.{ext}"
    for counter in itertools.count(1):
        yield folder / f"{stem}_{counter}.{ext}"


def _place(src: Path, kind: str, folder: Path, session: Session, stands_for: Optional[Path] = None) -> Path:
    """src를 folder의 새 이름으로 옮긴다. 있는 파일을 덮어쓰지 않는다. 실패하면 OSError, 원본은 그대로.

    stands_for: src가 원본을 다시 묶은 것이면 그 원본. 옮긴 것을 확인한 뒤 원본까지 지운다."""
    original = stands_for or src

    def rename(source: Path, digest: str) -> Path:
        for dst in _names(session, kind, src.suffix[1:], folder):
            if dst.exists():
                continue
            session.moved[original] = (dst, source, digest)
            journal.save(session)
            try:
                os.rename(source, dst)  # Windows에서는 dst가 있으면 실패한다 (os.replace는 덮어쓴다)
            except FileExistsError:
                continue
            except OSError:
                del session.moved[original]
                raise
            if source != original and not _discard_original(original, dst, digest):
                raise OSError(f"{dst} changed after it was saved")
            return dst

    try:
        # 원본의 이름만 바꾸면 지울 것이 없으므로 내용을 읽지 않는다.
        return rename(src, "" if src == original else _digest(src))
    except OSError:
        if src.parent == folder or not src.exists():
            raise
    # 다른 드라이브면 복사한다.
    part = session.temp(folder, "part")
    try:
        shutil.copyfile(src, part)
        if part.stat().st_size != src.stat().st_size:
            raise OSError("incomplete copy")
        dst = rename(part, _digest(src))
    except OSError:
        _discard(part)
        raise
    if src != original:
        _discard(src)
    return dst


def _already_moved(src: Path, session: Session) -> Optional[Path]:
    """지난 실행이 src의 사본을 제자리에 놓고 src를 지우기 전에 꺼졌으면, 마저 지우고 그 위치를 준다."""
    dst, via, digest = session.moved.get(src, (None, None, ""))
    if dst is None or via.exists():  # via가 남아 있으면 이름을 바꾸기 전이다
        return None
    return dst if _discard_original(src, dst, digest) else None


def _discard(path: Path) -> None:
    """작업 파일만 넘긴다. 원본 영상은 _discard_original로 지운다."""
    try:
        path.unlink(missing_ok=True)
    except (OSError, ValueError):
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
    # 1.0.7 이하가 쓰고 정리하는 ssakkimchi_recording 폴더와 나눈다.
    return Path(tempfile.gettempdir()) / "ssakkimchi_work"


KINDS = {"whole": "record_recovered", "partial": "record_partial", "damaged": "record_damaged"}


def recover_sessions(sessions: list[Session]) -> list[tuple[Path, str]]:
    """지난 실행이 남긴 영상을 저장 폴더에 두고 (위치, 상태)를 돌려준다.

    옮기지 못한 영상은 있던 자리에 두고 상태를 left로 알린다. 다음에 다시 한다."""
    recovered: list[tuple[Path, str]] = []
    for session in sessions:
        try:
            recovered += _recover(session)
        except Exception:
            log.exception("recovering %s failed", session.id)
            recovered += [(p, "left") for p in session.files if p.is_file()]
    return recovered


def _recover(session: Session) -> list[tuple[Path, str]]:
    found: list[tuple[Path, str]] = []
    waiting: list[Path] = []
    sources: list[str] = []  # 이번에 우리 눈으로 본 원본의 상태
    # 같은 녹화의 원본이 온전하면 그 길이로 GIF가 잘렸는지도 알 수 있다.
    seconds = max((_mp4_seconds(p) for p in session.files if p.suffix == ".mp4" and p.is_file()), default=0.0)

    def state_of(path: Path) -> str:
        return _gif_state(path, seconds) if path.suffix == ".gif" else _video_state(path)

    def settle(src: Path) -> None:
        before = session.moved.get(src, (None,))[0]
        if not src.exists():
            if before is not None and before.is_file():
                found.append((before, state_of(before)))  # 옮긴 뒤 알리기 전에 꺼졌다
            elif not src.parent.exists():
                waiting.append(src)  # 뽑아 둔 드라이브일 수 있다
            return
        if _has_no_video(src):
            _discard(src)  # 녹화를 시작하며 만든 빈 파일이거나 머리 부분뿐이다
            return
        placed = _already_moved(src, session)
        if placed is not None:
            state = state_of(placed)
        else:
            state, folder = state_of(src), captures_dir()
            repacked = _repack(src, session) if state == "partial" and src.suffix == ".mp4" else None
            if repacked is not None:
                placed, state = _place(repacked, KINDS["whole"], folder, session, stands_for=src), "whole"
            else:
                placed = _place(src, KINDS[state], folder, session)
        found.append((placed, state))
        if src.suffix == ".mp4":
            sources.append(state)
        if src.exists():
            waiting.append(src)  # 지우지 못했다. 옮긴 기록이 있으니 다음에 지우기만 한다

    for src in session.files:
        try:
            settle(src)
        except OSError:
            log.exception("recovering %s failed", src)
            waiting.append(src)
            found.append((src, "left"))

    source_is_safe = any(state != "damaged" for state in sources)
    for temp in session.temps:
        if temp in session.files or not session.is_disposable(temp):
            continue
        # 다 만든 GIF이거나 열리는 원본을 보지 못했으면, 중간 파일이라도 버리지 않는다.
        if temp.suffix == ".gif" and temp.is_file() and temp.stat().st_size:
            state = _gif_state(temp, seconds)
            if not source_is_safe or (state == "whole" and seconds):
                try:
                    found.append((_place(temp, KINDS[state], captures_dir(), session), state))
                except OSError:
                    waiting.append(temp)
                    found.append((temp, "left"))
                continue
        _discard(temp)

    if waiting:
        session.files = waiting
        session.temps = [p for p in session.temps if p not in waiting and p.exists()]
        journal.save(session)
    else:
        journal.drop(session)
    return found


class _GifConvertWorker(QThread):
    # (저장 폴더에 놓은 GIF, 우리가 만든 그 파일임을 확인하고 바뀌지 않게 열어 둔 파일 또는 None)
    done = Signal(object, object)
    failed = Signal(str)

    def __init__(self, ffmpeg: str, src_mp4: Path, palette_png: Path, gif: Path,
                 place: Callable[[Path], Path]) -> None:
        super().__init__()
        self._ffmpeg = ffmpeg
        self._src = src_mp4
        self._palette = palette_png
        self._gif = gif
        self._place = place
        self._digest = ""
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
        if not _gif_is_closed(gif):
            return False
        rc, decoded = self._run_ffmpeg(["-xerror", "-i", str(gif), "-f", "null", "-"])
        return rc == 0 and _same_length(decoded, seconds)

    def run(self) -> None:
        """원본은 여기서 지우지 않는다. done을 받은 쪽이 정리한다."""
        error, whole = "", False
        try:
            error, whole = self._convert()
        except Exception as exc:
            log.exception("gif conversion failed")
            error = f"GIF 변환 예외: {exc}"
        _discard(self._palette)
        if self._cancelled or error:
            _discard(self._gif)
            if not self._cancelled:
                self.failed.emit(error)
            return
        final, proof = self._gif, None
        try:
            final = self._place(self._gif)
            if whole and final != self._gif:
                proof = _open_if_ours(final, self._digest)
        except Exception:
            log.exception("checking the saved gif failed")
        self.done.emit(final, proof)

    def _convert(self) -> tuple[str, bool]:
        """(실패 이유 또는 빈 문자열, 원본이 온전한지)"""
        expected = _mp4_seconds(self._src)
        if expected:
            self._limit_s = 60 + 10 * expected  # 실측은 길이의 0.2배 안쪽
        scale = f"fps={GIF_FPS},scale='min({GIF_SCALE_WIDTH},iw)':-1:flags=lanczos"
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
        # 끝까지 열어 본 이 내용이 저장 폴더에 그대로 놓였는지를 나중에 확인한다.
        self._digest = _digest(self._gif)
        if not self._opens_to_the_end(self._gif, seconds):
            return "만든 GIF가 끝까지 열리지 않음", False
        return "", _same_length(expected, seconds)


class _MoveWorker(QThread):
    """영상을 저장 폴더로 옮긴다. 다른 드라이브면 긴 복사가 되므로 화면 스레드 밖에서 한다."""
    done = Signal(object)  # 둔 위치. 녹화된 내용이 없어 치웠으면 None

    def __init__(self, src: Path, place: Callable[[Path], Optional[Path]]) -> None:
        super().__init__()
        self._src, self._place = src, place

    def run(self) -> None:
        final: Optional[Path] = self._src
        try:
            final = self._place(self._src)
        except Exception:
            log.exception("moving the recording failed")
        self.done.emit(final)


class RecordingController(QObject):
    """단일 녹화 세션 관리. 동시 녹화 금지.

    - started: ffmpeg가 떴을 때
    - progress(int): 1초마다 elapsed 초
    - finished(path, kind, kept): 최종 파일 저장 완료. kind는 'mp4' 또는 'gif'.
      kept는 온전한지 확신할 수 없어 함께 남긴 원본의 위치 또는 None
    - failed(message, kept): 어느 단계에서든 실패. kept는 남긴 영상의 위치 또는 None
    - recovered([(path, 상태)]): 지난 실행이 남긴 영상을 저장 폴더에 둠
    - rescuing: 녹화가 스스로 끊겨, 남은 영상을 확인하고 다시 묶기 시작함
    """

    started = Signal()
    progress = Signal(int)
    finished = Signal(object, str, object)
    failed = Signal(str, object)
    recovered = Signal(object)
    rescuing = Signal()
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
        self._hold = False          # 종료를 묻는 중: 원본을 지우지 않는다
        self._held: Optional[tuple[Path, Optional[BinaryIO]]] = None  # 그동안 끝난 변환의 결과
        self._mover: Optional[_MoveWorker] = None
        self._after_move: Callable[[Path], None] = lambda _path: None
        self._cancelled = False
        self._earlier: list[tuple[Session, Path, Optional[Path]]] = []
        # 녹화 도중 인코더가 꺼져 따로 남은 앞부분 영상. finished나 failed가 올 때 읽는다.
        self.earlier_videos: list[Path] = []
        # 남겼지만 열리지 않는 조각. earlier_videos나 kept에는 넣지 않는다.
        self.broken_videos: list[Path] = []
        # 열리지만 이번에 다시 묶지 못한 영상. 기록에 남아 다음 실행 때 다시 한다.
        self.unfinished_videos: list[Path] = []
        self._elapsed = 0
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)
        # 시작하자마자 꺼진 인코더를 1초 시계까지 기다리면 그동안의 화면이 빠진다.
        self._start_check = QTimer(self)
        self._start_check.setInterval(START_CHECK_MS)
        self._start_check.timeout.connect(self._on_start_check)
        self._failed_encoders: set[str] = set()  # 이 PC에서 시작하지 못한 인코더. 다음 녹화에서는 뒤로 미룬다
        self._died_at_start: set[str] = set()    # 그중 이번 시작에서 꺼진 것. 모두 꺼지면 인코더 탓이 아니므로 되돌린다
        self._encoders_checked = False
        self._async_done.connect(self._on_async_stop_complete)

    def recover_leftovers(self) -> None:
        """앱 시작 시 한 번. 목록은 지금 읽고, 확인과 이동은 뒤에서 한다."""
        sessions, strays = [], []
        try:
            # 새 녹화를 시작하기 전에 봐야 지금 녹화 중인 파일과 섞이지 않는다.
            sessions = journal.load()
            strays = journal.unrecorded(sessions, list(dict.fromkeys((captures_dir(), _workspace()))))
        except Exception:
            log.exception("looking for unfinished recordings failed")
        if not sessions and not strays:
            return

        def _run() -> None:
            # 기록에 없는 원본은 옮기거나 지우지 않고 위치만 알린다.
            found = recover_sessions(sessions) + [(p, "left") for p in strays]
            if found:
                self.recovered.emit(found)

        threading.Thread(target=_run, name="recover-recordings", daemon=True).start()

    def is_active(self) -> bool:
        return self._proc is not None or self.is_saving()

    def is_saving(self) -> bool:
        """정지한 뒤 파일을 마무리하거나 GIF로 바꾸는 중인지."""
        return self._stopping or self._gif_worker is not None or self._mover is not None

    def is_converting(self) -> bool:
        return self._gif_worker is not None

    def last_encoder(self) -> str:
        """이번 실행에서 마지막 녹화가 쓴 인코더. 녹화한 적이 없으면 빈 글자."""
        return self._encoder

    def check_encoders(self) -> None:
        """영역을 고르는 동안 하드웨어 인코더를 시험해, 첫 녹화의 앞부분이 빠지지 않게 한다. 앱을 켠 뒤 한 번만."""
        if self._encoders_checked:
            return
        self._encoders_checked = True

        def check(ffmpeg: str, encoder: str) -> None:
            if not _encoder_works(ffmpeg, encoder):
                log.info("encoder does not work on this PC: %s", encoder)
                self._failed_encoders.add(encoder)

        def check_all() -> None:
            ffmpeg = find_ffmpeg()
            for encoder in available_encoders() if ffmpeg else ():
                if encoder in HARDWARE_ENCODERS:
                    threading.Thread(target=check, args=(ffmpeg, encoder), name=f"check-{encoder}", daemon=True).start()

        threading.Thread(target=check_all, name="check-encoders", daemon=True).start()

    def start(self, region: RecordRegion, mode: str = "mp4") -> Optional[str]:
        if self.is_active():
            return "이미 녹화 중"
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            return "ffmpeg.exe를 찾지 못함\n(~/.ssakkimchi/bin/ffmpeg.exe 에 두거나 PATH 등록)"
        # 사용 가능한 인코더 전부를 후보 큐로 — 첫 후보가 시작 직후 죽으면
        # _on_tick이 다음 후보로 자동 재시도한다.
        self._encoders = sorted(available_encoders(), key=self._failed_encoders.__contains__) or ["mpeg4"]
        self._died_at_start = set()
        self._mode = mode
        self._region = region
        self._earlier, self.earlier_videos = [], []
        self.broken_videos, self.unfinished_videos = [], []

        try:
            target_dir = captures_dir()
        except OSError:
            return "녹화를 저장할 폴더를 만들 수 없습니다"
        if not _is_writable(target_dir):
            # 다 녹화한 뒤에 알게 되지 않도록 먼저 확인한다.
            return f"저장 폴더에 쓸 수 없습니다 · 권한과 남은 용량을 확인해 주세요\n{target_dir}"
        try:
            workspace = _ascii_workspace_if_needed(target_dir)
            if workspace is not None and not _is_writable(workspace):
                raise OSError("not writable")
        except OSError:
            log.exception("the work folder is unavailable")
            return f"녹화용 임시 폴더를 쓸 수 없습니다 · 권한과 남은 용량을 확인해 주세요\n{_workspace()}"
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
        self._start_check.start()
        self.started.emit()
        return None

    def _open_session(self, mode: str, work_dir: Path, final_dir: Path) -> None:
        """이번 녹화가 쓸 파일을 정하고, 도중에 꺼져도 다음 실행이 찾을 수 있게 적어 둔다."""
        self._mode, self._final_dir = mode, final_dir
        self._cancelled, self._held = False, None
        self._session = Session()
        self._mp4_path = self._session.path(work_dir, "mp4")
        self._session.files = [self._mp4_path]
        journal.save(self._session)
        try:
            self._mp4_path.open("xb").close()
        except OSError:
            self._close_session()
            raise

    def _close_session(self, *left: Path) -> None:
        """결과를 사용자에게 넘겼다. 최종 이름으로 옮기지 못한 파일(left)은 다음 실행 때 다시 옮긴다.

        폴더째 보이지 않으면 뽑힌 드라이브일 수 있으므로 기록을 남긴다."""
        waiting = [p for p in dict.fromkeys((*left, *self._session.files))
                   if self._session.owns(p) and (p.exists() or not p.parent.exists())]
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

    def _on_start_check(self) -> None:
        if self._proc is None or self._stopping or self._elapsed >= 2:
            self._start_check.stop()
        elif self._proc.poll() is not None:
            self._on_tick()

    def _on_tick(self) -> None:
        if self._proc is None or self._stopping:
            return
        if self._proc.poll() is not None:
            rc = self._proc.returncode
            self._proc = None
            log.error("ffmpeg died unexpectedly (rc=%s, encoder=%s)", rc, self._encoder)
            # 시작 직후 사망 = 인코더 초기화 실패 가능성 → 남은 후보로 자동 재시도.
            # 그 뒤의 사망은 이미 녹화한 내용이 있으므로 그냥 실패 처리.
            if self._elapsed < 2 and self._encoders:
                if self._encoder not in self._failed_encoders:
                    self._failed_encoders.add(self._encoder)
                    self._died_at_start.add(self._encoder)
                ffmpeg = find_ffmpeg()
                if ffmpeg and self._mp4_path is not None and self._use_a_fresh_file():
                    nxt = self._encoders.pop(0)
                    log.info("retrying with fallback encoder: %s", nxt)
                    if self._launch(ffmpeg, nxt) is None:
                        return
            if self._elapsed < 2:
                self._failed_encoders -= self._died_at_start
            self._tick.stop()
            self._fail(f"녹화가 비정상 종료됨 (rc={rc}, 인코더={self._encoder})")
            return
        self._elapsed += 1
        self.progress.emit(self._elapsed)

    def _use_a_fresh_file(self) -> bool:
        """다음 인코더가 쓸 파일을 정한다. 이미 쓴 내용이 있으면 덮어쓰지 않게 따로 남기고 새 파일을 쓴다."""
        session, path, final_dir = self._session, self._mp4_path, self._final_dir
        try:
            if not path.exists() or _has_no_video(path):
                return True
        except OSError:
            pass  # 알 수 없으면 내용이 있다고 본다
        try:
            self._open_session(self._mode, path.parent, final_dir or path.parent)
        except OSError:
            log.exception("creating another recording file failed")
            self._session, self._mp4_path, self._final_dir = session, path, final_dir
            return False
        self._earlier.append((session, path, final_dir))
        return True

    def _settle_earlier(self, then: Callable[[], None]) -> None:
        """인코더가 바뀌기 전에 녹화한 영상도 확인해 저장 폴더로 옮긴 뒤 then을 부른다."""
        if not self._earlier:
            then()
            return
        self._session, self._mp4_path, self._final_dir = self._earlier.pop(0)

        def moved(path: Optional[Path]) -> None:
            self._close_session(*filter(None, [path]))
            if path is not None and path not in self.broken_videos:
                self.earlier_videos.append(path)
            self._settle_earlier(then)

        self._move(self._mp4_path, moved, self._rescue)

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
        if self._cancelled:
            return  # 종료하는 중이다. 영상은 다음 실행 때 찾는다
        if not ok:
            self._fail("녹화를 끝까지 저장하지 못했습니다 · 영상이 열리지 않을 수 있습니다")
            return
        self._after_ffmpeg_stop()

    def cancel(self) -> None:
        """앱이 바로 꺼질 때: 녹화나 변환을 멈추고 영상은 남긴다.

        남은 영상은 다음 실행 때 recover_leftovers()가 저장 폴더에 두고 알린다."""
        proc, self._proc = self._proc, None
        self._cancelled = True
        self._drop_held()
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
        mover, self._mover = self._mover, None
        release(mover, WORKER_STOP_MS)

    def _drop_held(self) -> None:
        held, self._held = self._held, None
        if held is not None and held[1] is not None:
            held[1].close()

    def hold_source(self, hold: bool) -> None:
        """종료를 묻는 동안 변환이 끝나도 원본을 지우지 않는다. 풀면 미뤄 둔 마무리를 한다."""
        self._hold = hold
        held = self._held
        if not hold and held is not None:
            self._held = None
            self._on_gif_done(*held)

    def _move_to_final(self, src: Path) -> Path:
        """저장 폴더의 최종 이름으로 옮긴다. 옮기지 못하면 있는 자리에 두고 그 위치를 돌려준다."""
        try:
            return _place(src, "record", self._final_dir or src.parent, self._session)
        except OSError:
            log.exception("moving %s to the captures folder failed", src)
            return src

    def _rescue(self, src: Path) -> Optional[Path]:
        """정상으로 끝나지 않은 녹화를 확인하고 저장 폴더로 옮긴다. 뒤에서 돈다.

        조각으로 끝난 영상은 길이 정보가 없어 보통 MP4로 다시 묶는다. 끝까지 읽히는데도 묶지 못하면
        (용량 부족 등) 작업 파일과 기록을 그대로 두어 다음 실행이 다시 한다. 원본 조각은 _place가
        다시 묶은 파일이 제자리에 있는 것을 확인한 뒤에만 지운다."""
        if _has_no_video(src):
            _discard(src)
            return None
        # 길이가 적힌 파일은 정상으로 마무리된 것이다. 긴 영상을 끝까지 풀어 보지 않는다.
        opens = _shows_a_frame(src)
        state = "whole" if _mp4_seconds(src) and opens is not False else _video_state(src)
        if state == "damaged":
            self.broken_videos.append(src)
        repacked = _repack(src, self._session) if state == "partial" else None
        if state == "partial" and repacked is None and (opens is None or _readable_seconds(src)):
            self.unfinished_videos.append(src)
            return src
        kind = "record" if state == "whole" or repacked else KINDS[state]
        try:
            final = _place(repacked or src, kind, self._final_dir or src.parent, self._session,
                           stands_for=src if repacked else None)
        except OSError:
            log.exception("moving %s to the captures folder failed", src)
            if repacked is not None:
                _discard(repacked)
                self.unfinished_videos.append(src)
            return src
        if state == "damaged":
            self.broken_videos[-1] = final
        return final

    def _move(self, src: Path, report: Callable[[Optional[Path]], None],
              place: Optional[Callable[[Path], Optional[Path]]] = None) -> None:
        """뒤에서 옮기고, 끝나면 화면 스레드에서 report(최종 위치)를 부른다."""
        self._after_move = report
        self._mover = _MoveWorker(src, place or self._move_to_final)
        self._mover.done.connect(self._on_moved)
        self._mover.start()

    def _on_moved(self, path) -> None:
        mover, self._mover = self._mover, None
        if mover is None:
            return  # 신호가 오는 사이에 취소됐다
        release(mover, WORKER_STOP_MS)
        self._after_move(path)

    def _fail(self, message: str) -> None:
        """실패를 알린다. 녹화한 영상이 있으면 저장 폴더에 남기고 위치를 함께 보낸다."""
        def report(kept: Optional[Path]) -> None:
            self._close_session(*filter(None, [kept]))
            if kept in self.broken_videos:
                kept = None
            self._settle_earlier(lambda: self.failed.emit(message, kept))

        src = self._mp4_path
        try:
            if src is None or not src.exists():
                report(None)
                return
            if _has_no_video(src):
                _discard(src)
                report(None)
                return
        except OSError:
            log.exception("checking %s failed", src)
        self.rescuing.emit()
        self._move(src, report, self._rescue)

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
            worker = _GifConvertWorker(ffmpeg, self._mp4_path, self._session.temp(folder, "colors.png"),
                                       self._session.temp(folder, "gif"), self._move_to_final)
            worker.done.connect(self._on_gif_done)
            worker.failed.connect(self._on_gif_failed)
            self._gif_worker = worker
            worker.start()
        else:
            self._move(self._mp4_path, lambda path: self._finish(path, "mp4", None))

    def _finish(self, path: Path, kind: str, kept: Optional[Path]) -> None:
        self._close_session(*filter(None, [path, kept]))
        self._settle_earlier(lambda: self.finished.emit(path, kind, kept))

    def _release_worker(self) -> None:
        # 신호는 스레드가 끝나기 직전에 온다. 끝나기 전에 놓으면 앱이 죽는다.
        worker, self._gif_worker = self._gif_worker, None
        release(worker, WORKER_STOP_MS)

    def _on_gif_done(self, gif, proof) -> None:
        if self._gif_worker is None or self._mp4_path is None:
            if proof is not None:
                proof.close()
            return  # 신호가 오는 사이에 취소됐다. 원본은 그대로 둔다
        if self._hold:
            self._held = (gif, proof)
            return
        self._release_worker()
        source = self._mp4_path
        if proof is not None:
            with proof:  # 확인한 GIF를 아직 아무도 바꾸지 못한다
                _discard(source)
        if source.exists():
            log.warning("keeping the source video: gif=%s", gif)
            self._move(source, lambda kept: self._finish(gif, "gif", kept))
        else:
            self._finish(gif, "gif", None)

    def _on_gif_failed(self, message: str) -> None:
        if self._gif_worker is None:
            return
        self._release_worker()
        self._fail(f"GIF로 바꾸지 못했습니다 ({message})")
