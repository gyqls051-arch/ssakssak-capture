import ctypes
import logging
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from ssakkimchi import ui
from ssakkimchi.app import SsakKimchiApp
from ssakkimchi.icons import app_icon
from ssakkimchi.logging_setup import get_logger, setup_logging
from ssakkimchi.single_instance import FIRST, SECOND, InstanceServer, claim_instance
from ssakkimchi.threads import any_unfinished
from ssakkimchi.tokens import APP_NAME, APP_USER_MODEL_ID
from ssakkimchi.version import version_string


def _set_taskbar_identity(log) -> None:
    """작업 표시줄에서 파이썬이 아니라 이 앱으로 묶이게 한다. 창을 만들기 전에 불러야 한다."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_USER_MODEL_ID))
    except (AttributeError, OSError):
        log.warning("AppUserModelID could not be set")


def main():
    setup_logging()
    log = get_logger("main")
    log.info("=== %s starting ===", version_string())

    _set_taskbar_identity(log)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    ui.install(app)
    app.setApplicationDisplayName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    # 녹화 파일 정리나 설정 쓰기를 시작하기 전에, 이 사용자 폴더를 쓰는 앱이 하나뿐인지 정한다.
    claim = claim_instance()
    if claim != FIRST:
        log.info("not the first instance: %s", claim)
        if claim != SECOND:
            box = ui.MessageBox(APP_NAME, "이미 켜져 있지만 응답하지 않습니다",
                                "작업 관리자에서 끝낸 뒤 다시 켜 주세요.")
            box.addButton("닫기", QMessageBox.AcceptRole)
            box.exec()
        sys.exit(0)

    # 앱을 만드는 동안에도 다른 실행이 우리를 알아보게 먼저 연다.
    # 1.0.7 이하는 파일 잠금을 모르고 이 연결만 확인한다. 요청은 이벤트 루프가 돌 때 처리된다.
    ssakkimchi = None

    def handle_other_launch(_message: str) -> None:
        if ssakkimchi is not None:
            ssakkimchi.bring_to_front()

    _server = InstanceServer(handle_other_launch)

    try:
        ssakkimchi = SsakKimchiApp()
    except Exception:
        log.exception("SsakKimchiApp init failed")
        raise

    # 이벤트 루프 종료 직전에도 PrtSc 레지스트리 안전망 복원을 보장.
    # (OS 로그오프 등으로 quit()을 안 거치고 app이 내려가는 경로 대비)
    app.aboutToQuit.connect(ssakkimchi._restore_prtsc_on_exit)
    # 같은 경로에서 녹화 중이던 영상도 열리는 파일로 마무리한다.
    app.aboutToQuit.connect(ssakkimchi._recorder.cancel)
    _region_overlay = getattr(ssakkimchi, "_shared_region_overlay", None)
    if _region_overlay is not None:
        app.aboutToQuit.connect(_region_overlay.dismiss)

    try:
        ssakkimchi.start()
    except Exception:
        log.exception("SsakKimchiApp.start() failed")
        raise

    log.info("entering event loop")
    rc = app.exec()
    log.info("event loop exited with %s", rc)
    if any_unfinished():
        # 멈춘 작업 스레드를 두고 보통 방식으로 끝내면 Qt가 앱을 강제 종료(오류)시킨다.
        # 종료 정리는 aboutToQuit에서 이미 끝났다.
        log.warning("a worker thread is still running, leaving without waiting")
        logging.shutdown()
        sys.stdout and sys.stdout.flush()
        os._exit(rc)
    sys.exit(rc)


if __name__ == "__main__":
    main()
