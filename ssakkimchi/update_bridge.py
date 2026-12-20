from PySide6.QtCore import QObject, Signal, Slot, Qt


class UpdateBridge(QObject):
    received = Signal(dict)
    called = Signal(object)

    def __init__(self, callback):
        super().__init__()
        self._callback = callback
        self.received.connect(self._deliver, Qt.QueuedConnection)
        self.called.connect(self._call, Qt.QueuedConnection)

    @Slot(dict)
    def _deliver(self, result):
        self._callback(result)

    @Slot(object)
    def _call(self, fn):
        fn()
