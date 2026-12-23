"""The row of pictures waiting to be sent with the next message, each with a button to take it out."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from chata.chat import attachments
from chata.ui.kit import icons, theme

TILE = 56


class AttachmentBar(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._paths: list[str] = []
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

    def clear(self) -> None:
        self._paths = []
        self._rebuild()

    def _remove(self, path: str) -> None:
        self._paths.remove(path)
        self._rebuild()

    def _rebuild(self) -> None:
        while (item := self._row.takeAt(0)) is not None:
            if w := item.widget():
                w.setParent(None)
                w.deleteLater()
        for path in self._paths:
            self._row.addWidget(self._tile(path))
        self._row.addStretch(1)
        self.setVisible(bool(self._paths))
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
        remove = QPushButton()
        remove.setObjectName("IconBtn")
        remove.setIcon(icons.icon("close", theme.INK))
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.clicked.connect(lambda: self._remove(path))
        lay.addWidget(thumb)
        lay.addWidget(remove, 0, Qt.AlignmentFlag.AlignTop)
        return frame
