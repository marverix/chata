"""The tools the model can use: what each does, and the setup that is made once. Which of them a chat may use
is chosen in that chat, in the menu next to the send button."""
import threading

from PySide6.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QPushButton, QWidget

from chata.chat import pandoc
from chata.core.settings import Settings
from chata.ui.kit import icons, theme
from chata.ui.kit.widgets import Card, muted_label, scrolling_column, status_html
from chata.ui.workers import Worker


class ToolsPage(QWidget):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self._install: Worker | None = None
        self._cancel = threading.Event()
        lay = scrolling_column(self)
        lay.addWidget(muted_label(self.tr(
            "Set a tool up here once. Then allow it for a chat with the tools button next to Send: every chat "
            "keeps its own choice."), wrap=True))

        lay.addWidget(self._card("Wikipedia", self.tr(
            "Searches Wikipedia. It needs no key but covers encyclopedic knowledge only, not news or prices. "
            "The search query is sent to Wikipedia."))[0])

        card, self.langsearch_status = self._card("LangSearch", self.tr(
            "Searches the whole web. Create a free API key at langsearch.com (no card needed) and paste it here. "
            "The search query is sent to LangSearch."))
        self.langsearch_key = QLineEdit(settings.langsearch_api_key)
        self.langsearch_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.langsearch_key.setPlaceholderText(self.tr("LangSearch API key"))
        self.langsearch_key.setAccessibleName(self.tr("LangSearch API key"))
        self.langsearch_key.editingFinished.connect(self._langsearch_key_changed)
        card.body.addSpacing(12)
        card.body.addWidget(self.langsearch_key)
        lay.addWidget(card)
        self._show_langsearch_status()

        lay.addWidget(self._card(self.tr("Web pages and downloads"), self.tr(
            "Reads pages from search results and from links you type. It can also offer to download a file: you "
            "confirm every download and choose where it goes."))[0])
        lay.addWidget(self._card(self.tr("Files in a folder"), self.tr(
            "Lists, searches and reads the files in one folder, which you choose in the chat. It cannot change "
            "them, and hidden files stay hidden."))[0])
        lay.addWidget(self._card(self.tr("Creating documents"), self.tr(
            "Prepares a text, Markdown, Word or OpenDocument file. You see the text first and choose where to "
            "save it."))[0])

        card, self.pandoc_status = self._card(self.tr("File conversion (pandoc)"), self.tr(
            "Converts attached files and files in the folder, for example Markdown to Word, exactly and much "
            "faster than a model can rewrite them. The model only says what to convert; you choose where the "
            "result goes. It uses pandoc %1 (free software, GPL), downloaded once from its GitHub releases "
            "(about %2 MB) and checked before use.").replace("%1", pandoc.VERSION)
            .replace("%2", str(round(pandoc.asset().size / 1e6)) if pandoc.asset() else "?"))
        self.pandoc_btn = QPushButton()
        self.pandoc_btn.clicked.connect(self._pandoc_clicked)
        self.pandoc_error = muted_label("", "Warning", wrap=True)
        row = QHBoxLayout()
        row.addWidget(self.pandoc_btn)
        row.addStretch(1)
        card.body.addSpacing(12)
        card.body.addLayout(row)
        card.body.addWidget(self.pandoc_error)
        lay.addWidget(card)
        self._show_pandoc()
        lay.addStretch(1)
        QApplication.instance().aboutToQuit.connect(self._stop_install)

    def _card(self, title: str, description: str) -> tuple[Card, QWidget]:
        card = Card()
        status = muted_label(status_html(theme.OK, self.tr("Ready")))
        head = QHBoxLayout()
        head.addWidget(muted_label(title, "CardTitle"), 1)
        head.addWidget(status)
        card.body.addLayout(head)
        card.body.addSpacing(8)
        card.body.addWidget(muted_label(description, wrap=True))
        return card, status

    def _show_langsearch_status(self) -> None:
        ready = bool(self.settings.langsearch_api_key)
        text = self.tr("Ready") if ready else self.tr("Needs an API key")
        self.langsearch_status.setText(status_html(theme.OK if ready else theme.MUTED, text, ready))

    def _langsearch_key_changed(self) -> None:
        self.settings.langsearch_api_key = self.langsearch_key.text().strip()
        self.settings.save()
        self._show_langsearch_status()

    def _show_pandoc(self, error: str = "") -> None:
        ready, busy = pandoc.installed() is not None, self._install is not None
        if not busy:
            text = self.tr("Ready") if ready else self.tr("Not installed")
            self.pandoc_status.setText(status_html(theme.OK if ready else theme.MUTED, text, ready))
        theme.set_primary(self.pandoc_btn, not ready and not busy)
        self.pandoc_btn.setEnabled(busy or ready or pandoc.asset() is not None)
        self.pandoc_btn.setText(self.tr("Cancel") if busy else self.tr("Remove") if ready else self.tr("Install"))
        self.pandoc_btn.setIcon(icons.icon("close", theme.INK) if busy else
                                icons.icon("trash", theme.INK) if ready else icons.icon("download", theme.BG))
        self.pandoc_error.setText(error)
        self.pandoc_error.setVisible(bool(error))

    def _pandoc_clicked(self) -> None:
        if self._install is not None:
            self._cancel.set()
            return
        if pandoc.installed() is not None:
            pandoc.remove()
            self._show_pandoc()
            return
        self._cancel.clear()
        self._install = Worker(lambda progress: pandoc.install(progress, self._cancel.is_set), self)
        self._install.progress.connect(self._progress)
        self._install.done.connect(lambda _: self._installed(""))
        self._install.failed.connect(lambda error: self._installed("" if self._cancel.is_set() else error))
        self._show_pandoc()
        self._progress(0, 1)
        self._install.start()

    def _progress(self, done: int, total: int) -> None:
        self.pandoc_status.setText(status_html(
            theme.WARN, self.tr("Downloading… %1%").replace("%1", str(done * 100 // max(total, 1)))))

    def _installed(self, error: str) -> None:
        self._install = None
        self._show_pandoc(error)

    def _stop_install(self) -> None:
        if self._install is not None:
            self._cancel.set()
            self._install.wait(5000)
