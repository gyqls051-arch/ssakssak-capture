import logging
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from ssakkimchi.app import SsakKimchiApp
from ssakkimchi.icons import app_icon
from ssakkimchi.logging_setup import get_logger, setup_logging
from ssakkimchi.single_instance import FIRST, SECOND, InstanceServer, claim_instance
from ssakkimchi.threads import any_unfinished
from ssakkimchi.version import version_string


def main():
    setup_logging()
    log = get_logger("main")
    log.info("=== %s starting ===", version_string())

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("싹싹김치 캡처")
    app.setWindowIcon(app_icon())
    app.setApplicationDisplayName("싹싹김치 캡처")
    app.setQuitOnLastWindowClosed(False)

    # 녹화 파일 정리나 설정 쓰기를 시작하기 전에, 이 사용자 폴더를 쓰는 앱이 하나뿐인지 정한다.
    claim = claim_instance()
    if claim != FIRST:
        log.info("not the first instance: %s", claim)
        if claim != SECOND:
            QMessageBox.information(None, "싹싹김치 캡처", "싹싹김치 캡처가 이미 켜져 있지만 응답하지 않습니다.\n"
                                    "작업 관리자에서 끝낸 뒤 다시 켜 주세요.")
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
