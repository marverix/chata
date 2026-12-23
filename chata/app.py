import signal
import sys

from PySide6.QtCore import QObject, QProcess, Qt, Slot
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QMessageBox, QSystemTrayIcon

from chata import APP_DISPLAY_NAME
from chata.system import estimate, hardware
from chata.ui import language
from chata.core import launch
from chata.ui import server_manager as sm
from chata.core.settings import Settings
from chata.ui.kit import theme
from chata.ui.kit.icons import app_icon
from chata.ui.main_window import MainWindow
from chata.ui.workers import Worker

def unsupported_reason(hw: hardware.HardwareInfo) -> str | None:
    if reason := hw.unsupported_platform:
        messages = {
            hardware.UNSUPPORTED_OS: QApplication.translate("App", "Chata runs on Windows, Linux and macOS only."),
            hardware.INTEL_MAC: QApplication.translate("App", "On a Mac, Chata needs Apple silicon; Intel Macs are not supported."),
            hardware.WINDOWS_ARM: QApplication.translate("App", "Windows on ARM is not supported: OpenVINO is not available for it."),
            hardware.UNSUPPORTED_ARCH: QApplication.translate("App", "This processor architecture is not supported."),
            hardware.NEEDS_INTEL: QApplication.translate("App", "On x86 computers Chata needs an Intel processor."),
        }
        detected = QApplication.translate("App", "Detected: %1").replace("%1", f"{hw.cpu_name} ({hw.arch})")
        return f"{messages[reason]}\n{detected}"
    cap = estimate.best_capacity(hw)
    if cap is None or not cap.usable or hw.ram_total_gb < 4:
        return QApplication.translate("App", "This computer is too weak to run even a small language model.")
    return None


class Launcher(QObject):
    """Lives in the main thread, so worker results arrive through the event loop."""

    def __init__(self, app: QApplication, settings: Settings):
        super().__init__(app)
        self.app, self.settings = app, settings
        # A plain non-modal label: a button-less QMessageBox can neither be closed nor stops blocking input.
        self.splash = QLabel(QApplication.translate("App", "Checking your hardware…"))
        self.splash.setWindowFlags(Qt.WindowType.SplashScreen | Qt.WindowType.WindowStaysOnTopHint)
        self.splash.setMargin(24)
        self.splash.show()
        self.probe = Worker(lambda _p: hardware.detect())
        self.probe.done.connect(self.on_hardware)
        self.probe.failed.connect(self.on_error)
        self.probe.start()

    @Slot(str)
    def on_error(self, message: str) -> None:
        self.splash.close()
        QMessageBox.critical(None, APP_DISPLAY_NAME, message)
        self.app.exit(1)

    @Slot(object)
    def on_hardware(self, hw: hardware.HardwareInfo) -> None:
        self.splash.close()
        if reason := unsupported_reason(hw):
            QMessageBox.critical(None, APP_DISPLAY_NAME, reason)
            self.app.exit(1)
            return
        self.manager = sm.ServerManager(self)
        self.window = MainWindow(hw, self.settings, self.manager)
        self.window.show()
        self._build_tray()
        self.app.aboutToQuit.connect(self.manager.stop)
        self.app.aboutToQuit.connect(self.window.models.shutdown)
        self.window.settings_page.restart_requested.connect(self.restart)

    def restart(self) -> None:
        self.manager.stop()
        self.window.models.shutdown()
        QProcess.startDetached(*launch.restart_command())
        self.app.quit()

    def _build_tray(self) -> None:
        app, manager, window = self.app, self.manager, self.window
        tray = self.tray = QSystemTrayIcon(app_icon(), app)
        menu = self.menu = QMenu()
        status = QAction(menu)
        status.setEnabled(False)
        toggle = QAction(menu)
        menu.addAction(status)
        menu.addAction(toggle)
        menu.addSeparator()
        show = menu.addAction(QApplication.translate("App", "Open Chata"))
        chat = menu.addAction(QApplication.translate("App", "Open chat"))
        menu.addSeparator()
        quit_action = menu.addAction(QApplication.translate("App", "Quit"))

        def refresh(_state: str = "") -> None:
            names = {
                sm.RUNNING: QApplication.translate("App", "Server: running"),
                sm.STARTING: QApplication.translate("App", "Server: starting…"),
                sm.FAILED: QApplication.translate("App", "Server: failed"),
                sm.STOPPED: QApplication.translate("App", "Server: stopped"),
            }
            status.setText(f"● {names[manager.state]}" + (f" ({manager.model_id})" if manager.state == sm.RUNNING else ""))
            busy = manager.state in (sm.RUNNING, sm.STARTING)
            toggle.setText(QApplication.translate("App", "Stop server") if busy else QApplication.translate("App", "Start server"))
            tray.setIcon(app_icon(manager.state))
            tray.setToolTip(f"{APP_DISPLAY_NAME} — {names[manager.state]}")

        def open_tab(widget) -> None:
            window.tabs.setCurrentWidget(widget)
            window.show()
            window.raise_()
            window.activateWindow()

        answered: list[int] = []  # the chat the last notification was about

        def notify(sid: int, title: str, ok: bool) -> None:
            answered[:] = [sid]
            text = (QApplication.translate("App", "The answer is ready: %1") if ok
                    else QApplication.translate("App", "The model could not answer: %1"))
            tray.showMessage(APP_DISPLAY_NAME, text.replace("%1", title), app_icon(manager.state))

        def open_answer() -> None:
            if answered:
                window.chat.open_session(answered[0])
                open_tab(window.chat)
                window.showNormal()  # it may be minimized

        window.chat.answered_away.connect(notify)
        tray.messageClicked.connect(open_answer)
        manager.state_changed.connect(refresh)
        toggle.triggered.connect(window.dashboard._toggle)
        show.triggered.connect(lambda: open_tab(window.dashboard))
        chat.triggered.connect(lambda: open_tab(window.chat))
        quit_action.triggered.connect(lambda: (manager.stop(), app.quit()))
        if sys.platform == "darwin":
            # A click on a menu bar icon opens its menu there; the hidden window comes back from the Dock.
            app.applicationStateChanged.connect(
                lambda state: state == Qt.ApplicationState.ApplicationActive and not window.isVisible()
                and open_tab(window.tabs.currentWidget()))
        else:
            tray.activated.connect(
                lambda reason: reason == QSystemTrayIcon.ActivationReason.Trigger and open_tab(window.dashboard))
        tray.setContextMenu(menu)
        refresh()
        tray.show()


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setQuitOnLastWindowClosed(False)
    settings = Settings.load()
    language.install(app, settings.language)
    theme.install(app)
    app.setWindowIcon(app_icon())
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # let Ctrl+C in the terminal quit the app
    launcher = Launcher(app, settings)  # noqa: F841  (keeps the objects alive)
    return app.exec()
