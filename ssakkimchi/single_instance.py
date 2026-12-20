"""같은 사용자 폴더를 쓰는 앱은 하나만 켜진다.

누가 첫 앱인지는 파일 잠금으로 정한다. 동시에 켜져도 Windows가 한쪽에만 주고, 앱이 죽으면 알아서 풀린다.
QLocalServer는 먼저 켜진 앱을 앞으로 부르는 데만 쓴다 (1.0.7 이하는 잠금 없이 이것만 쓴다)."""
import ctypes
import msvcrt
import os
import sys
import time
from typing import BinaryIO, Callable, Optional

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .logging_setup import get_logger
from .paths import user_root


log = get_logger("single_instance")

IS_WINDOWS = sys.platform.startswith("win")
ERROR_ALREADY_EXISTS = 183

if IS_WINDOWS:
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
else:
    _kernel32 = None

# installer.iss 의 MyAppMutex(Local\ 뒤의 이름)와 같아야 한다(앱 안 업데이트 때 설치 프로그램이 앱이 끝나기를 기다린다).
# SSAK_CAPTURE_INSTANCE_KEY 는 시험용: 실제로 쓰는 앱 창을 건드리지 않고 설치·다시 켜기를 시험할 때만 다른 이름을 준다.
INSTANCE_KEY = os.environ.get("SSAK_CAPTURE_INSTANCE_KEY") or "SSAKKIMCHI_CAPTURE_SINGLE_INSTANCE_v1"
HANDSHAKE_TIMEOUT_MS = 800
RETRY_COUNT = 3
OTHER_START_TIMEOUT_S = 15   # 먼저 켜진 앱이 준비될 때까지

FIRST, SECOND, NOT_RESPONDING = "first", "second", "not_responding"

_lock_file: Optional[BinaryIO] = None  # 앱이 끝날 때까지 열어 둔다


def _take_lock() -> bool:
    """잠금을 얻으면 True, 다른 앱이 쥐고 있으면 False. 잠글 수 없는 환경이면 True."""
    global _lock_file
    if _lock_file is not None:
        return True
    try:
        user_root().mkdir(parents=True, exist_ok=True)
        handle = (user_root() / "instance.lock").open("a+b")
    except OSError:
        log.exception("instance lock unavailable")
        return True
    try:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        return False
    _lock_file = handle
    return True


def claim_instance() -> str:
    """FIRST면 계속 켠다. SECOND면 먼저 켜진 앱을 앞으로 불렀으니 끝낸다."""
    deadline = time.monotonic() + OTHER_START_TIMEOUT_S
    while True:
        first = _take_lock()
        if already_running():
            return SECOND
        if first:
            return FIRST
        if time.monotonic() > deadline:
            return NOT_RESPONDING
        time.sleep(0.2)


def already_running() -> bool:
    for _ in range(RETRY_COUNT):
        socket = QLocalSocket()
        socket.connectToServer(INSTANCE_KEY)
        if socket.waitForConnected(HANDSHAKE_TIMEOUT_MS):
            try:
                socket.write(b"show")
                socket.flush()
                socket.waitForBytesWritten(HANDSHAKE_TIMEOUT_MS)
                # 켜지는 중인 앱은 조금 뒤에 읽는다. 먼저 끊으면 요청이 사라진다. 읽고 나면 저쪽에서 끊는다.
                socket.waitForDisconnected(OTHER_START_TIMEOUT_S * 1000)
            finally:
                socket.disconnectFromServer()
            return True
    return False


class InstanceServer(QObject):
    def __init__(self, on_message: Callable[[str], None]) -> None:
        super().__init__()
        self._on_message = on_message
        self._mutex_handle = None
        self._already_locked = False
        if IS_WINDOWS and _kernel32 is not None:
            mutex_name = f"Local\\{INSTANCE_KEY}"
            handle = _kernel32.CreateMutexW(None, False, mutex_name)
            err = ctypes.get_last_error()
            if handle:
                if err == ERROR_ALREADY_EXISTS:
                    _kernel32.CloseHandle(handle)
                    self._already_locked = True
                    log.warning("instance mutex already held: %s", mutex_name)
                    return
                self._mutex_handle = handle
            else:
                log.warning("instance mutex create failed (err=%s)", err)
        QLocalServer.removeServer(INSTANCE_KEY)
        self._server = QLocalServer(self)
        # listen() 와 connect() 사이에 다른 실행이 붙으면 newConnection 신호를 놓칠 수 있다.
        # 신호를 먼저 연결한 뒤 listen 한다.
        self._server.newConnection.connect(self._on_new_connection)
        self._server.listen(INSTANCE_KEY)

    def close(self) -> None:
        if self._mutex_handle is not None and _kernel32 is not None:
            _kernel32.CloseHandle(self._mutex_handle)
            self._mutex_handle = None

    def _on_new_connection(self) -> None:
        conn: Optional[QLocalSocket] = self._server.nextPendingConnection()
        if conn is None:
            return
        # 연결이 이미 도착해 데이터가 버퍼에 있어도 waitForReadyRead 가 곧바로 False 를 돌려줄 수 있다.
        # bytesAvailable 을 함께 보고, 연결 자체가 왔으면 데이터 유무와 상관없이 앞으로 부른다.
        deadline = time.monotonic() + HANDSHAKE_TIMEOUT_MS / 1000.0
        while conn.bytesAvailable() == 0 and time.monotonic() < deadline:
            remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
            if not conn.waitForReadyRead(remaining_ms):
                break
        try:
            data = bytes(conn.readAll()).decode("utf-8", errors="ignore")
        except Exception:
            data = ""
        self._on_message(data)
        conn.disconnectFromServer()
