"""The tools the model can use: what each does, and the setup that is made once. Which of them a chat may use
is chosen in that chat, in the menu next to the send button."""
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

from chata.core.settings import Settings
from chata.ui.kit import theme
from chata.ui.kit.widgets import Card, muted_label, scrolling_column, status_html


class ToolsPage(QWidget):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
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
        lay.addStretch(1)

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
