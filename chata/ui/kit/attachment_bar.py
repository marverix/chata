"""The row of pictures and documents waiting to be sent with the next message, each with a button to take
it out."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from chata.chat import attachments, documents
from chata.ui.kit import icons, theme

TILE = 56
NAME_WIDTH = 160


class AttachmentBar(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._paths: list[str] = []  # pictures
        self._documents: dict[str, documents.Document] = {}  # by path; read when they were attached
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(8)
        self.hide()

    def paths(self) -> list[str]:
        return list(self._paths)

    def add(self, new: list[str]) -> None:
        for path in new:
            if path not in self._paths and len(self._paths) < attachments.MAX_IMAGES:
                self._paths.append(path)
        self._rebuild()

    def documents(self) -> list[documents.Document]:
        return list(self._documents.values())

    def add_document(self, path: str, document: documents.Document) -> None:
        self._documents[path] = document
        self._rebuild()

    def clear(self) -> None:
        self._paths, self._documents = [], {}
        self._rebuild()

    def clear_images(self) -> None:
        if self._paths:
            self._paths = []
            self._rebuild()

    def _remove(self, path: str) -> None:
        if self._documents.pop(path, None) is None:
            self._paths.remove(path)
        self._rebuild()

    def _rebuild(self) -> None:
        while (item := self._row.takeAt(0)) is not None:
            if w := item.widget():
                w.setParent(None)
                w.deleteLater()
        for path in self._paths:
            self._row.addWidget(self._tile(path))
        for path, document in self._documents.items():
            self._row.addWidget(self._document_tile(path, document))
        self._row.addStretch(1)
        self.setVisible(bool(self._paths or self._documents))
        self.changed.emit()

    def _tile(self, path: str) -> QWidget:
        frame = QFrame()
        frame.setObjectName("Attachment")
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)
        thumb = QLabel()
        thumb.setFixedSize(TILE, TILE)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview = attachments.thumbnail(path)
        if preview:
            thumb.setPixmap(QPixmap(str(preview)).scaled(
                TILE, TILE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        thumb.setToolTip(Path(path).name)
        lay.addWidget(thumb)
        lay.addWidget(self._remove_button(path), 0, Qt.AlignmentFlag.AlignTop)
        return frame

    def _document_tile(self, path: str, document: documents.Document) -> QWidget:
        frame = QFrame()
        frame.setObjectName("Attachment")
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(10, 6, 6, 6)
        lay.setSpacing(6)
        icon = QLabel()
        icon.setPixmap(icons.pixmap("file", theme.INK, 24))
        name = QLabel()
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setText(name.fontMetrics().elidedText(document.name, Qt.TextElideMode.ElideMiddle, NAME_WIDTH))
        name.setFixedHeight(TILE)  # as tall as a picture tile
        frame.setToolTip(path)
        lay.addWidget(icon)
        lay.addWidget(name)
        lay.addWidget(self._remove_button(path), 0, Qt.AlignmentFlag.AlignTop)
        return frame

    def _remove_button(self, path: str) -> QPushButton:
        remove = QPushButton()
        remove.setObjectName("IconBtn")
        remove.setIcon(icons.icon("close", theme.INK))
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.clicked.connect(lambda: self._remove(path))
        return remove
