"""Owns the server subprocess and reports its state to the UI."""
import urllib.request
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QTimer, Signal

from chata.core import launch, network

STOPPED, STARTING, RUNNING, FAILED = "stopped", "starting", "running", "failed"


class ServerManager(QObject):
    state_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = STOPPED
        self.port = 8000
        self.host = network.LOCAL_HOST  # what the server is bound to; we reach it through localhost either way
        self.model_id = ""
        self.device = ""
        self.last_output = ""
        self._proc: QProcess | None = None
        self._timer = QTimer(self, interval=700)
        self._timer.timeout.connect(self._poll)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    @property
    def on_network(self) -> bool:
        return self.host == network.ALL_INTERFACES

    def start(self, model_dir: Path, model_id: str, device: str, port: int | None, on_network: bool = False) -> None:
        """`port` None means a random free one."""
        if self._proc is not None:
            return
        host = network.ALL_INTERFACES if on_network else network.LOCAL_HOST
        # Checked first: with the port taken the health poll would be answered by whoever holds it.
        if port is None:
            port = network.random_free_port(host)
        elif not network.port_is_free(port, host):
            self._refuse(QCoreApplication.translate("ServerManager", "Port %1 is already in use.").replace("%1", str(port)))
            return
        if port is None:
            self._refuse(QCoreApplication.translate("ServerManager", "No free port found."))
            return
        self.host, self.port, self.model_id, self.device, self.last_output = host, port, model_id, device, ""
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read)
        proc.finished.connect(self._finished)
        program, args = launch.command(
            "chata.server",
            ["--model-dir", str(model_dir), "--model-id", model_id, "--device", device,
             "--host", host, "--port", str(port)])
        proc.start(program, args)
        self._proc = proc
        self._set(STARTING)
        self._timer.start()

    def _refuse(self, reason: str) -> None:
        self.last_output, self.state = reason, FAILED
        self.state_changed.emit(FAILED)  # also when it had failed already

    def stop(self) -> None:
        if self._proc is None:
            return
        self._timer.stop()
        proc, self._proc = self._proc, None
        proc.finished.disconnect(self._finished)
        proc.terminate()
        if not proc.waitForFinished(3000):
            proc.kill()
            proc.waitForFinished(2000)
        self._set(STOPPED)

    def _read(self) -> None:
        if self._proc:
            self.last_output = (self.last_output + bytes(self._proc.readAllStandardOutput()).decode(errors="replace"))[-4000:]

    def _finished(self, code: int, _status) -> None:
        self._timer.stop()
        self._proc = None
        self._set(FAILED if self.state == STARTING or code != 0 else STOPPED)

    def _poll(self) -> None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=0.3):
                ok = True
        except OSError:
            ok = False
        if ok and self.state == STARTING:
            self._set(RUNNING)

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.state_changed.emit(state)
