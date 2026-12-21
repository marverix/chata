from PySide6.QtWidgets import QMainWindow, QTabWidget

from chata import server_manager as sm
from chata.hardware import HardwareInfo
from chata.sessions import SessionStore
from chata.settings import Settings
from chata.ui.chat_page import ChatPage
from chata.ui.dashboard import DashboardPage
from chata.ui.icons import app_icon
from chata.ui.models_page import ModelsPage
from chata.ui.settings_page import SettingsPage


class MainWindow(QMainWindow):
    def __init__(self, hw: HardwareInfo, settings: Settings, manager: sm.ServerManager):
        super().__init__()
        self.setWindowTitle("Chata")
        self.resize(960, 640)
        self.manager = manager
        self.tabs = QTabWidget()
        self.dashboard = DashboardPage(hw, settings, manager)
        self.models = ModelsPage(
            hw, settings, self.dashboard.capacity,
            lambda repo: repo == settings.active_model and manager.state in (sm.RUNNING, sm.STARTING),
        )
        self.chat = ChatPage(manager, SessionStore(), self.dashboard._toggle, settings)
        self.tabs.addTab(self.dashboard, self.tr("Dashboard"))
        self.tabs.addTab(self.models, self.tr("Models"))
        self.settings_page = SettingsPage(settings)
        self.tabs.addTab(self.chat, self.tr("Chat"))
        self.tabs.addTab(self.settings_page, self.tr("Settings"))
        self.setCentralWidget(self.tabs)

        self.dashboard.need_model.connect(lambda: self.tabs.setCurrentWidget(self.models))
        self.models.model_ready.connect(self._model_ready)
        manager.state_changed.connect(self._state_changed)
        self._state_changed(manager.state)

    def _model_ready(self, repo: str) -> None:
        self.dashboard.refresh()
        if repo:
            self.tabs.setCurrentWidget(self.dashboard)

    def _state_changed(self, state: str) -> None:
        self.setWindowIcon(app_icon(state))
        names = {sm.RUNNING: self.tr("Server running"), sm.STARTING: self.tr("Server starting…"),
                 sm.FAILED: self.tr("Server failed"), sm.STOPPED: self.tr("Server stopped")}
        self.statusBar().showMessage(f"● {names[state]}")

    def closeEvent(self, event) -> None:  # closing the window keeps the app in the tray
        event.ignore()
        self.hide()
