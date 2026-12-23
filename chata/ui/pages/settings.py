from huggingface_hub import HfApi
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QScrollArea,
    QFrame, QSpinBox, QVBoxLayout, QWidget,
)

from chata.ui import language
from chata.chat import attachments
from chata.core import network
from chata.core.settings import Settings
from chata.ui.kit import theme
from chata.ui.kit.widgets import Card, muted_label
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

        # Web search: the engine is picked in the chat; here is only the key LangSearch needs
        self.langsearch_key = QLineEdit(settings.langsearch_api_key)
        self.langsearch_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.langsearch_key.setPlaceholderText(self.tr("LangSearch API key"))
        self.langsearch_key.editingFinished.connect(self._langsearch_key_changed)
        search_hint = muted_label(self.tr(
            "Optional. Wikipedia needs no key but covers encyclopedic knowledge only, not news or prices. "
            "LangSearch searches the whole web: create a free API key at langsearch.com (no card needed) and "
            "paste it here. You can then allow it in the chat's tools menu, next to the send button."), wrap=True)
        search_card = Card(self.tr("Web search"))
        search_card.body.addWidget(search_hint)
        search_card.body.addSpacing(12)
        search_card.body.addWidget(self.langsearch_key)
        search_card.body.addStretch(1)

        cols = QHBoxLayout()
        cols.setSpacing(14)
        cols.addWidget(lang_card, 1)
        cols.addWidget(search_card, 1)

        # Images (the chat attaches them when the model can look at pictures)
        self.image_copy = QCheckBox(self.tr("Keep a copy of attached images"))
        self.image_copy.setChecked(settings.image_copy)
        self.image_copy.toggled.connect(lambda on: self._set("image_copy", on))
        copy_hint = muted_label(self.tr(
            "The copy stays in Chata's data folder, so a chat keeps its pictures after you move or delete the "
            "original. Off: only the path is remembered, and a picture disappears from the history when its "
            "file does."), wrap=True)
        self.image_downscale = QCheckBox(self.tr("Shrink large images before the model sees them"))
        self.image_downscale.setChecked(settings.image_downscale)
        self.image_downscale.toggled.connect(lambda on: self._set("image_downscale", on))
        shrink_hint = muted_label(self.tr(
            "Faster and lighter on memory: the longer side is limited to %1 px. Off: the original size, which "
            "can be much slower, especially on an integrated GPU.").replace("%1", str(attachments.MAX_SIDE)), wrap=True)
        image_card = Card(self.tr("Images"))
        for widget in (self.image_copy, copy_hint, self.image_downscale, shrink_hint):
            image_card.body.addWidget(widget)
            image_card.body.addSpacing(4 if isinstance(widget, QCheckBox) else 12)

        # Server: where it listens
        random_port = QRadioButton(self.tr("Random free port (%1–%2)")
                                   .replace("%1", str(network.RANDOM_PORTS[0])).replace("%2", str(network.RANDOM_PORTS[-1])))
        fixed_port = QRadioButton(self.tr("Fixed port"))
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.port.setValue(settings.port)
        self.port.setFixedWidth(110)
        self.port.setAccessibleName(self.tr("Fixed port"))
        fixed = settings.port_mode == "fixed"
        (fixed_port if fixed else random_port).setChecked(True)
        self.port.setEnabled(fixed)
        fixed_port.toggled.connect(self._port_mode_changed)
        self.port.valueChanged.connect(lambda value: self._set("port", value))
        port_row = QHBoxLayout()
        port_row.setSpacing(10)
        port_row.addWidget(fixed_port)
        port_row.addWidget(self.port)
        port_row.addStretch(1)
        on_network = QCheckBox(self.tr("Listen on all network interfaces (0.0.0.0)"))
        on_network.setChecked(settings.listen_on_network)
        on_network.toggled.connect(lambda on: self._set("listen_on_network", on))
        danger = muted_label(self.tr(
            "⚠ This makes the server available to your whole network. It has no password and no encryption, so "
            "anyone who can reach this computer can use the model. This can be dangerous: at your own risk."), "Warning", wrap=True)
        server_card = Card(self.tr("Server"))
        server_card.body.addWidget(muted_label(self.tr("Changes apply the next time the server starts."), wrap=True))
        server_card.body.addSpacing(12)
        server_card.body.addWidget(random_port)
        server_card.body.addSpacing(6)
        server_card.body.addLayout(port_row)
        server_card.body.addSpacing(16)
        server_card.body.addWidget(on_network)
        server_card.body.addSpacing(4)
        server_card.body.addWidget(danger)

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
        lay.addWidget(server_card)
        lay.addWidget(image_card)
        lay.addWidget(hf_card)
        lay.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.addWidget(scroll)

    def _port_mode_changed(self, fixed: bool) -> None:
        self.port.setEnabled(fixed)
        self._set("port_mode", "fixed" if fixed else "random")

    def _set(self, name: str, value: bool | int | str) -> None:
        setattr(self.settings, name, value)
        self.settings.save()

    def _language_changed(self) -> None:
        self.settings.language = self.language.currentData()
        self.settings.save()
        self.restart_btn.show()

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
