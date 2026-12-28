"""시험용 창. 무엇이 어디에 보이는지 미리 알고 있어 결과 파일과 비교할 수 있다.

사용법: python stage.py <pattern|titled|page|moving> x y w h [그림.png]"""
import sys
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QScrollArea, QWidget

from stage_code import BITS, COLUMNS, ROWS


class Clock(QWidget):
    """지금 시각(밀리초)을 흑백 칸 20개로 보여 준다. 녹화한 장면마다 언제 찍혔는지 읽을 수 있다."""

    def paintEvent(self, _event):
        now = int(time.time() * 1000) % (1 << BITS)
        p = QPainter(self)
        w, h = self.width() // COLUMNS, self.height() // ROWS
        p.fillRect(self.rect(), QColor("#808080"))
        for i in range(BITS):
            on = now >> i & 1
            p.fillRect(i % COLUMNS * w, i // COLUMNS * h, w, h, QColor("white" if on else "black"))


kind, x, y, w, h = sys.argv[1], *map(int, sys.argv[2:6])
app = QApplication(sys.argv[:1])
flags = Qt.WindowStaysOnTopHint | (Qt.Window if kind == "titled" else Qt.FramelessWindowHint | Qt.Tool)
if kind == "moving":
    win = Clock()
    timer = QTimer(win)
    timer.setTimerType(Qt.PreciseTimer)
    timer.timeout.connect(win.update)
    timer.start(16)
elif kind == "page":
    win = QScrollArea()
    win.setFrameShape(QFrame.NoFrame)
    win.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    win.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    body = QLabel()
    body.setPixmap(QPixmap(sys.argv[6]))
    body.setFixedSize(body.pixmap().size())  # adjustSize는 화면의 2/3까지만 키운다
    win.setWidget(body)
else:
    win = QLabel()
    win.setPixmap(QPixmap(sys.argv[6]))
win.setWindowFlags(flags)
win.setWindowTitle("시험 창")
win.setFixedSize(w, h)
win.move(x, y)
win.show()
win.raise_()
win.activateWindow()
QTimer.singleShot(300, lambda: print("ready", flush=True))
app.exec()
