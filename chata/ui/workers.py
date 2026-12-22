from collections.abc import Callable

from PySide6.QtCore import QThread, Signal


class Worker(QThread):
    """Runs fn(progress_callback) off the UI thread."""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object, object)  # Python ints: byte counts overflow Qt's 32-bit int

    def __init__(self, fn: Callable, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn(lambda a, b: self.progress.emit(a, b)))
        except Exception as e:  # surfaced in the UI
            self.failed.emit(str(e))
