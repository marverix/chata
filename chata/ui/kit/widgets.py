"""Small building blocks shared by the pages: cards with key/value rows, chips, status dots."""
import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from chata.ui.kit import theme


class Card(QFrame):
    """A white rounded panel with an optional title; `add_row` adds a key on the left, a value on the right."""

    def __init__(self, title: str = ""):
        super().__init__()
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(22, 18, 22, 18)
        self.body.setSpacing(0)
        self._rows = 0
        if title:
            self.body.addWidget(muted_label(title, "CardTitle"))
            self.body.addSpacing(8)

    def add_row(self, key: str, value: str | QWidget) -> QWidget:
        row = QFrame()
        row.setObjectName("Row")
        row.setProperty("first", self._rows == 0)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 9, 0, 9)
        lay.setSpacing(16)
        lay.addWidget(muted_label(key))
        lay.addStretch(1)
        widget = QLabel(value) if isinstance(value, str) else value
        lay.addWidget(widget)
        self.body.addWidget(row)
        self._rows += 1
        return widget


def scrolling_column(page: QWidget) -> QVBoxLayout:
    """Fill a page with one column of cards that scrolls; returns the layout to add them to."""
    content = QWidget()
    content.setObjectName("Plain")
    column = QVBoxLayout(content)
    column.setContentsMargins(0, 0, 6, 0)
    column.setSpacing(14)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(content)
    QVBoxLayout(page).addWidget(scroll)
    return column


def muted_label(text: str, name: str = "Muted", wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


def chip(text: str, checked: bool = False, icon=None) -> QPushButton:
    """A rounded toggle button for filters and options."""
    button = QPushButton(text)
    button.setObjectName("Chip")
    button.setCheckable(True)
    button.setChecked(checked)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon is not None:
        button.setIcon(icon)
    return button


def dot(color: str, filled: bool = True) -> str:
    """Rich text for a coloured status dot (hollow when the thing is off)."""
    return f'<span style="color:{color}">{"&#9679;" if filled else "&#9675;"}</span>'


def status_html(color: str, text: str, filled: bool = True) -> str:
    return f"{dot(color, filled)}&nbsp; {html.escape(text)}"


def state_color(state: str) -> str:
    from chata.ui import server_manager as sm
    return {sm.RUNNING: theme.OK, sm.STARTING: theme.WARN, sm.FAILED: theme.BAD}.get(state, theme.MUTED)
