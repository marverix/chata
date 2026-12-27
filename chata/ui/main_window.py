from PySide6.QtWidgets import QMainWindow, QMessageBox

from chata.ui import server_manager as sm
from chata.system.hardware import HardwareInfo
from chata.chat.sessions import SessionStore
from chata.core.settings import Settings
from chata.ui.pages.chat import ChatPage
from chata.ui.kit import theme
from chata.ui.pages.dashboard import DashboardPage
from chata.ui.kit.icons import app_icon
from chata.ui.pages.models import ModelsPage
from chata.ui.kit.nav import NavStack
from chata.ui.pages.settings import SettingsPage
from chata.ui.pages.tools import ToolsPage


class MainWindow(QMainWindow):
    def __init__(self, hw: HardwareInfo, settings: Settings, manager: sm.ServerManager):
        super().__init__()
        self.setWindowTitle("Chata")
        self.resize(1040, 680)
        self.setMinimumSize(860, 560)
        self.manager = manager
        self.tabs = NavStack()  # the name is kept from the days of QTabWidget: app.py switches pages through it
        self.dashboard = DashboardPage(hw, settings, manager)
        self.models = ModelsPage(
            hw, settings, self.dashboard.capacity,
            lambda repo: repo == settings.active_model and manager.state in (sm.RUNNING, sm.STARTING),
        )
        self.chat = ChatPage(manager, SessionStore(), self.dashboard._toggle, settings)
        self.tools_page = ToolsPage(settings)
        self.settings_page = SettingsPage(settings)
        self.tabs.addTab(self.dashboard, "home", self.tr("Dashboard"), self.tr("Your computer and the server"))
        self.tabs.addTab(self.models, "models", self.tr("Models"), self.tr("Find and download models"))
        self.tabs.addTab(self.chat, "chat", self.tr("Chat"), self.tr("Talk to the local model"))
        self.tabs.addTab(self.tools_page, "tools", self.tr("Tools"), self.tr("What the model can use in the chat"))
        self.tabs.addTab(self.settings_page, "settings", self.tr("Settings"), self.tr("Language, server, account"))
        self.tabs.set_header_action(self.chat, self.chat.font_btn)
        self.setCentralWidget(self.tabs)

        self.chat.badge_changed.connect(self._chat_badge)
        self.chat.tools_page_requested.connect(lambda: self.tabs.setCurrentWidget(self.tools_page))
        self.tabs.logo_clicked.connect(lambda: self.tabs.setCurrentWidget(self.dashboard))
        self.dashboard.need_model.connect(lambda: self.tabs.setCurrentWidget(self.models))
        self.dashboard.open_chat.connect(lambda: self.tabs.setCurrentWidget(self.chat))
        self.models.model_ready.connect(self._model_ready)
        self.models.use_requested.connect(self._use_model)
        manager.state_changed.connect(self._state_changed)
        self._state_changed(manager.state)

    def _model_ready(self, repo: str) -> None:
        self.dashboard.refresh()
        if repo:
            self.tabs.setCurrentWidget(self.dashboard)

    def _chat_badge(self, state: str) -> None:
        color, note = {"busy": (theme.BUSY, self.tr("writing an answer")),
                       "new": (theme.OK, self.tr("new answer"))}.get(state, (None, ""))
        self.tabs.set_badge(self.chat, color, note)

    def _use_model(self, repo: str) -> None:
        if self.manager.state in (sm.RUNNING, sm.STARTING):
            if not self._confirm_restart(repo):
                return
            self.manager.stop()
        self.models.select(repo)  # also switches to the dashboard
        self.dashboard._toggle()

    def _confirm_restart(self, repo: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, self.tr("Chata"),
                          self.tr("The server is running. Using %1 requires restarting it, and everything the current "
                                  "model is doing will be interrupted.").replace("%1", repo),
                          parent=self)
        restart = box.addButton(self.tr("Restart server"), QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(self.tr("Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)  # Enter must not interrupt anything
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is restart

    def _state_changed(self, state: str) -> None:
        self.models.server_changed()
        self.setWindowIcon(app_icon(state))
        names = {sm.RUNNING: self.tr("Server running"), sm.STARTING: self.tr("Server starting…"),
                 sm.FAILED: self.tr("Server failed"), sm.STOPPED: self.tr("Server stopped")}
        text = names[state]
        port = self.tr("port")
        if state in (sm.RUNNING, sm.STARTING) and self.manager.model_id:
            text += f" · {self.manager.model_id} · {self.manager.device} · {port} {self.manager.port}"
        self.tabs.set_status(state, text)

    def closeEvent(self, event) -> None:  # closing the window keeps the app in the tray
        event.ignore()
        self.hide()
