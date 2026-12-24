"""The conversation as widgets: one bubble per message with an avatar, the model's on the left, the user's on
the right. Widgets (not one rich-text document) because Qt rich text has no rounded corners, and so that the
reply being written and its animation change without redrawing the whole history.

The texts shown here come from the caller already translated.
"""
import math

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen, QPixmap, QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QTextBrowser, QVBoxLayout, QWidget,
)

from chata.ui.kit import icons, theme

AVATAR = 36
BUBBLE_SHARE = 0.82  # how much of the width a bubble may take
_PAD_X, _PAD_Y = 16, 12


class TextView(QTextBrowser):
    """Rich text as tall as its content; the page scrolls, not the message."""

    def __init__(self, size: int, muted: bool = False):
        super().__init__()
        self.setObjectName("MessageText")
        self.setOpenLinks(False)
        self.anchorClicked.connect(QDesktopServices.openUrl)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)
        self.size_px = size
        color = f"color: {theme.MUTED};" if muted else ""
        self.setStyleSheet(f"#MessageText {{ font-size: {size}px; {color} background: transparent; border: 0; "
                           f"padding: 0; border-radius: 0; }}")

    def set_content(self, html: str) -> None:
        self.setHtml(html)
        self._space_out()
        self.fit()

    def _space_out(self) -> None:
        """Qt's Markdown leaves paragraphs touching each other: give them air and a taller line."""
        cursor = QTextCursor(self.document())
        block = self.document().begin()
        while block.isValid():
            cursor.setPosition(block.position())
            fmt = block.blockFormat()
            if "\ufffc" not in block.text():  # 130% of a picture's height would be a big hole under it
                fmt.setLineHeight(130.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            if not cursor.currentTable():
                last = not block.next().isValid()
                in_list = block.textList() is not None and block.next().textList() is not None
                fmt.setBottomMargin(0 if last else self.size_px * (0.25 if in_list else 0.75))
                if fmt.headingLevel() and block.blockNumber():
                    fmt.setTopMargin(self.size_px * 0.5)
            fmt.setNonBreakableLines(False)  # long lines of code wrap instead of hiding behind a scroll bar
            cursor.setBlockFormat(fmt)
            block = block.next()

    def natural_width(self) -> int:
        """The width the text would take without wrapping."""
        doc = self.document()
        was = doc.textWidth()
        doc.setTextWidth(-1)
        width = math.ceil(doc.idealWidth())
        doc.setTextWidth(was)
        return width

    def fit(self) -> None:
        doc = self.document()
        width = self.viewport().width()
        doc.setTextWidth(width)
        height = math.ceil(doc.size().height())
        if doc.idealWidth() > width + 1:  # a line of code that cannot wrap: room for the scroll bar
            height += self.horizontalScrollBar().sizeHint().height()
        self.setFixedHeight(height + 2)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.fit()

    def wheelEvent(self, event) -> None:
        if abs(event.angleDelta().y()) >= abs(event.angleDelta().x()):
            event.ignore()  # scrolls the conversation
        else:
            super().wheelEvent(event)


class TypingDots(QWidget):
    """Three dots lighting up in turn: something is going on."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(34, 16)
        self._step = 0
        self._timer = QTimer(self, interval=280)
        self._timer.timeout.connect(self._tick)

    def _tick(self) -> None:
        self._step = (self._step + 1) % 3
        self.update()

    def showEvent(self, event) -> None:
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            on = i == self._step
            p.setBrush(QColor(theme.INK if on else theme.LINE2))
            radius = 3.6 if on else 3.0
            p.drawEllipse(QRectF(6 + i * 11 - radius, 8 - radius, 2 * radius, 2 * radius))
        p.end()


def _line_label(size: int) -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setStyleSheet(f"color: {theme.MUTED}; font-size: {max(size - 2, 12)}px;")
    return label


class Activity(QWidget):
    """What the model is doing right now, with the dots."""

    def __init__(self, size: int):
        super().__init__()
        self.label = _line_label(size)
        self.label.setWordWrap(False)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.label)
        row.addWidget(TypingDots())
        row.addStretch(1)

    def set_text(self, text: str) -> None:
        self.label.setText(text)
        self.label.setVisible(bool(text))


class ToolLine(QWidget):
    """The trace a tool leaves in the reply: what was asked, and how it went."""

    def __init__(self, text: str, size: int, running: bool, icon_name: str):
        super().__init__()
        icon = QLabel()
        icon.setPixmap(icons.pixmap(icon_name, theme.MUTED, 18))
        label = _line_label(size)
        label.setText(text)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(label, 1)
        if running:
            row.addWidget(TypingDots(), 0, Qt.AlignmentFlag.AlignTop)


class ThinkingBlock(QWidget):
    """The model's reasoning, folded away behind its heading."""

    toggled = Signal(bool)

    def __init__(self, label: str, size: int, expanded: bool):
        super().__init__()
        self.label, self.expanded = label, expanded
        self.head = QPushButton()
        self.head.setObjectName("Disclosure")
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setStyleSheet(f"font-size: {max(size - 2, 12)}px;")
        self.head.clicked.connect(self._toggle)
        self.dots = TypingDots()
        self.dots.hide()
        self.text = TextView(max(size - 1, 12), muted=True)
        self.text.setVisible(expanded)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.head)
        row.addWidget(self.dots)
        row.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addLayout(row)
        lay.addWidget(self.text)
        self._title()

    def _title(self) -> None:
        self.head.setText(f"{'▾' if self.expanded else '▸'} {self.label}")

    def _toggle(self) -> None:
        self.expanded = not self.expanded
        self.text.setVisible(self.expanded)
        self._title()
        self.toggled.emit(self.expanded)


def _bubble(name: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName(name)
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(_PAD_X, _PAD_Y, _PAD_X, _PAD_Y - 3)  # the line height already leaves room below
    lay.setSpacing(10)
    return frame, lay


def _avatar(pixmap: QPixmap, tooltip: str) -> QLabel:
    label = QLabel()
    label.setFixedSize(AVATAR, AVATAR)
    label.setPixmap(pixmap)
    label.setToolTip(tooltip)
    label.setAccessibleName(tooltip)
    return label


def _framed_icon(name: str) -> QPixmap:
    """A line icon in a round frame, for those without a logo."""
    pm = QPixmap(AVATAR * 2, AVATAR * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(theme.LINE2), 1.5))
    p.drawEllipse(QRectF(0.75, 0.75, AVATAR - 1.5, AVATAR - 1.5))
    p.drawPixmap(8, 8, icons.pixmap(name, theme.INK, AVATAR - 16))
    p.end()
    return pm


class UserMessage(QWidget):
    def __init__(self, html: str, size: int, name: str):
        super().__init__()
        self.bubble, lay = _bubble("UserBubble")
        self.text = TextView(size)
        lay.addWidget(self.text)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addStretch(1)
        row.addWidget(self.bubble, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(_avatar(_framed_icon("user"), name), 0, Qt.AlignmentFlag.AlignTop)
        self.text.set_content(html)

    def set_max_width(self, width: int) -> None:
        self.bubble.setFixedWidth(min(width, self.text.natural_width() + 2 * _PAD_X + 6))


class ModelMessage(QWidget):
    """A reply: the model's logo and name, the tools it used, its reasoning, the answer, what it is doing."""

    def __init__(self, model: str, size: int):
        super().__init__()
        self.size_px = size
        logo = icons.model_logo(model, AVATAR) if model else None
        name = _line_label(size)
        name.setText(model)
        name.setVisible(bool(model))
        self.bubble, self.body = _bubble("ModelBubble")
        self.tools = QVBoxLayout()
        self.tools.setSpacing(6)
        self.body.addLayout(self.tools)
        self.thinking: ThinkingBlock | None = None
        self.answer = TextView(size)
        self.answer.hide()
        self.body.addWidget(self.answer)
        self.activity = Activity(size)
        self.activity.hide()
        self.body.addWidget(self.activity)
        column = QVBoxLayout()
        column.setSpacing(4)
        column.addWidget(name)
        column.addWidget(self.bubble)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(_avatar(logo or _framed_icon("models"), model), 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(column)
        row.addStretch(1)

    def set_max_width(self, width: int) -> None:
        self.bubble.setFixedWidth(width)  # fixed, so the bubble does not twitch while the reply grows

    def add_tool(self, text: str, running: bool = False, icon_name: str = "globe") -> None:
        self.tools.addWidget(ToolLine(text, self.size_px, running, icon_name))

    def clear_tools(self) -> None:
        while item := self.tools.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()

    def add_note(self, text: str, icon_name: str) -> None:
        """A line under the reply about how it ended."""
        self.body.addWidget(ToolLine(text, self.size_px, False, icon_name))

    def add_thinking(self, label: str, expanded: bool) -> ThinkingBlock:
        self.thinking = ThinkingBlock(label, self.size_px, expanded)
        self.body.insertWidget(1, self.thinking)  # under the tools
        return self.thinking


class Transcript(QScrollArea):
    """The scrolling list of messages. It follows new text unless the user has scrolled up."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Transcript")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._follow = True
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(lambda value: setattr(self, "_follow", value >= bar.maximum() - 8))
        bar.rangeChanged.connect(lambda _min, maximum: self._follow and bar.setValue(maximum))
        self._lay: QVBoxLayout | None = None
        self.messages: list[QWidget] = []
        self.clear()

    def clear(self) -> None:
        page = QWidget()
        page.setObjectName("Plain")
        self._lay = QVBoxLayout(page)
        self._lay.setContentsMargins(14, 14, 14, 14)
        self._lay.setSpacing(18)
        self._lay.addStretch(1)
        self.messages = []
        self.setWidget(page)  # deletes the old page

    def add(self, widget: QWidget) -> None:
        self._lay.insertWidget(self._lay.count() - 1, widget)
        if hasattr(widget, "set_max_width"):
            self.messages.append(widget)
            widget.set_max_width(self._bubble_width())

    def follow(self) -> None:
        """Back to the newest message, and stay there."""
        self._follow = True
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def _bubble_width(self) -> int:
        return max(int((self.viewport().width() - 28 - AVATAR - 10) * BUBBLE_SHARE), 240)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        for message in self.messages:
            message.set_max_width(self._bubble_width())
