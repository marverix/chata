from huggingface_hub import HfApi
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QFrame,
    QVBoxLayout, QWidget,
)

from chata.ui import language
from chata.chat import websearch
from chata.core.settings import Settings
from chata.ui.kit import theme
from chata.ui.kit.widgets import Card, chip, muted_label
from chata.ui.workers import Worker


class SettingsPage(QWidget):
    restart_requested = Signal()

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self._worker: Worker | None = None

        # Language
        self.language = QComboBox()
        self.language.addItem(self.tr("System default"), "")
        for code, name in language.available():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(self.language.findData(settings.language), 0))
        self.language.currentIndexChanged.connect(self._language_changed)
        self.restart_btn = QPushButton(self.tr("Restart now"))
        self.restart_btn.clicked.connect(self.restart_requested)
        self.restart_btn.hide()
        self.restart_note = muted_label(self.tr("The new language applies after a restart."), wrap=True)
        lang_row = QHBoxLayout()
        lang_row.addWidget(self.language, 1)
        lang_row.addWidget(self.restart_btn)
        lang_card = Card(self.tr("Language"))
        lang_card.body.addWidget(self.restart_note)
        lang_card.body.addSpacing(12)
        lang_card.body.addLayout(lang_row)
        lang_card.body.addStretch(1)

        # Web search
        self.engines = QButtonGroup(self)
        engine_row = QHBoxLayout()
        engine_row.setSpacing(8)
        for label, value in (("Wikipedia", websearch.WIKIPEDIA), ("LangSearch", websearch.LANGSEARCH)):
            button = chip(label, settings.search_engine == value)
            button.setProperty("engine", value)
            self.engines.addButton(button)
            engine_row.addWidget(button)
        engine_row.addStretch(1)
        self.engines.buttonClicked.connect(self._engine_changed)
        self.langsearch_key = QLineEdit(settings.langsearch_api_key)
        self.langsearch_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.langsearch_key.setPlaceholderText(self.tr("LangSearch API key"))
        self.langsearch_key.setEnabled(settings.search_engine == websearch.LANGSEARCH)
        self.langsearch_key.editingFinished.connect(self._langsearch_key_changed)
        search_hint = muted_label(self.tr(
            "Wikipedia needs no key but covers encyclopedic knowledge only, not news or prices. LangSearch "
            "searches the whole web: create a free API key at langsearch.com (no card needed). The chat sends "
            "your message to the chosen engine when \"Search the web\" is on."), wrap=True)
        search_card = Card(self.tr("Web search"))
        search_card.body.addLayout(engine_row)
        search_card.body.addSpacing(12)
        search_card.body.addWidget(self.langsearch_key)
        search_card.body.addSpacing(10)
        search_card.body.addWidget(search_hint)
        search_card.body.addStretch(1)

        cols = QHBoxLayout()
        cols.setSpacing(14)
        cols.addWidget(lang_card, 1)
        cols.addWidget(search_card, 1)

        # Hugging Face
        self.token = QLineEdit(settings.hf_token)
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("hf_…")
        self.token.returnPressed.connect(self.save)
        show = QCheckBox(self.tr("Show"))
        show.toggled.connect(
            lambda on: self.token.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        hint = muted_label(self.tr(
            "Optional. With a token, Hugging Face treats your downloads as authenticated: higher rate "
            "limits and access to gated models. It can help when anonymous downloads are throttled, but "
            "it cannot exceed your own connection speed. Create a token at "
            "huggingface.co/settings/tokens (read access is enough)."), wrap=True)
        self.save_btn = QPushButton(self.tr("Save"))
        self.save_btn.clicked.connect(self.save)
        theme.set_primary(self.save_btn, True)
        remove_btn = QPushButton(self.tr("Remove"))
        remove_btn.clicked.connect(self._remove_token)
        self.status = muted_label("", wrap=True)
        token_row = QHBoxLayout()
        token_row.setSpacing(10)
        token_row.addWidget(self.token, 1)
        token_row.addWidget(show)
        token_row.addWidget(self.save_btn)
        token_row.addWidget(remove_btn)
        hf_card = Card(self.tr("Hugging Face"))
        hf_card.body.addWidget(hint)
        hf_card.body.addSpacing(12)
        hf_card.body.addLayout(token_row)
        hf_card.body.addSpacing(6)
        hf_card.body.addWidget(self.status)

        content = QWidget()
        content.setObjectName("Plain")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(14)
        lay.addLayout(cols)
        lay.addWidget(hf_card)
        lay.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.addWidget(scroll)

    def _language_changed(self) -> None:
        self.settings.language = self.language.currentData()
        self.settings.save()
        self.restart_btn.show()

    def _engine_changed(self, button) -> None:
        self.settings.search_engine = button.property("engine")
        self.settings.save()
        self.langsearch_key.setEnabled(self.settings.search_engine == websearch.LANGSEARCH)

    def _remove_token(self) -> None:
        self.token.clear()
        self.save()

    def _langsearch_key_changed(self) -> None:
        self.settings.langsearch_api_key = self.langsearch_key.text().strip()
        self.settings.save()

    def save(self) -> None:
        token = self.token.text().strip()
        if not token:  # clearing the token needs no check
            self._store("")
            self.status.setText(self.tr("Token removed."))
            return
        self.save_btn.setEnabled(False)
        self.status.setText(self.tr("Checking token…"))
        self._worker = Worker(lambda _p: HfApi().whoami(token=token).get("name", ""), self)
        self._worker.done.connect(lambda name: self._verified(token, name))
        self._worker.failed.connect(self._rejected)
        self._worker.start()

    def _verified(self, token: str, name: str) -> None:
        self._store(token)
        self.save_btn.setEnabled(True)
        self.status.setText(self.tr("Saved. Signed in as %1.").replace("%1", name))

    def _rejected(self, error: str) -> None:
        self.save_btn.setEnabled(True)
        self.status.setText(self.tr("The token was not saved: %1").replace("%1", error))

    def _store(self, token: str) -> None:
        self.settings.hf_token = token
        self.settings.save()
