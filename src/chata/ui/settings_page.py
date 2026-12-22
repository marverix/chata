from huggingface_hub import HfApi
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
    QWidget,
)

from chata import language, websearch
from chata.settings import Settings
from chata.ui import theme
from chata.ui.workers import Worker


class SettingsPage(QWidget):
    restart_requested = Signal()

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self._worker: Worker | None = None

        self.token = QLineEdit(settings.hf_token)
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("hf_…")
        self.token.returnPressed.connect(self.save)
        show = QCheckBox(self.tr("Show"))
        show.toggled.connect(
            lambda on: self.token.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        row = QHBoxLayout()
        row.addWidget(self.token, 1)
        row.addWidget(show)

        hint = QLabel(self.tr(
            "Optional. With a token, Hugging Face treats your downloads as authenticated: higher rate "
            "limits and access to gated models. It can help when anonymous downloads are throttled, but "
            "it cannot exceed your own connection speed. Create a token at "
            "huggingface.co/settings/tokens (read access is enough)."))
        hint.setWordWrap(True)

        self.save_btn = QPushButton(self.tr("Save"))
        self.save_btn.clicked.connect(self.save)
        theme.set_primary(self.save_btn, True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        buttons = QHBoxLayout()
        buttons.addWidget(self.save_btn)
        buttons.addWidget(self.status, 1)

        self.language = QComboBox()
        self.language.addItem(self.tr("System default"), "")
        for code, name in language.available():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(self.language.findData(settings.language), 0))
        self.language.currentIndexChanged.connect(self._language_changed)
        self.restart_btn = QPushButton(self.tr("Restart now"))
        self.restart_btn.clicked.connect(self.restart_requested)
        self.restart_btn.hide()
        self.restart_note = QLabel(self.tr("The new language applies after a restart."))
        self.restart_note.hide()
        lang_row = QHBoxLayout()
        lang_row.addWidget(self.language, 1)
        lang_row.addWidget(self.restart_btn)
        lang_box = QGroupBox(self.tr("Language"))
        lang_form = QFormLayout(lang_box)
        lang_form.addRow(self.tr("Interface language"), lang_row)
        lang_form.addRow(self.restart_note)

        box = QGroupBox(self.tr("Hugging Face"))
        form = QFormLayout(box)
        form.addRow(self.tr("Access token"), row)
        form.addRow(hint)
        form.addRow(buttons)

        self.engine = QComboBox()
        self.engine.addItem("Wikipedia", websearch.WIKIPEDIA)
        self.engine.addItem("LangSearch", websearch.LANGSEARCH)
        self.engine.setCurrentIndex(max(self.engine.findData(settings.search_engine), 0))
        self.engine.currentIndexChanged.connect(self._engine_changed)
        self.langsearch_key = QLineEdit(settings.langsearch_api_key)
        self.langsearch_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.langsearch_key.setEnabled(settings.search_engine == websearch.LANGSEARCH)
        self.langsearch_key.editingFinished.connect(self._langsearch_key_changed)
        search_hint = QLabel(self.tr(
            "Wikipedia needs no key but covers encyclopedic knowledge only, not news or prices. LangSearch "
            "searches the whole web: create a free API key at langsearch.com (no card needed). The chat sends "
            "your message to the chosen engine when \"Search the web\" is on."))
        search_hint.setWordWrap(True)
        search_box = QGroupBox(self.tr("Web search"))
        search_form = QFormLayout(search_box)
        search_form.addRow(self.tr("Search engine"), self.engine)
        search_form.addRow(self.tr("LangSearch API key"), self.langsearch_key)
        search_form.addRow(search_hint)

        lay = QVBoxLayout(self)
        lay.addWidget(lang_box)
        lay.addWidget(search_box)
        lay.addWidget(box)
        lay.addStretch()

    def _language_changed(self) -> None:
        self.settings.language = self.language.currentData()
        self.settings.save()
        self.restart_note.show()
        self.restart_btn.show()

    def _engine_changed(self) -> None:
        self.settings.search_engine = self.engine.currentData()
        self.settings.save()
        self.langsearch_key.setEnabled(self.settings.search_engine == websearch.LANGSEARCH)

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
