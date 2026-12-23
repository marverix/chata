"""The window frame: a rail of icon buttons on the left, a page title, the page, and a status line."""
import html

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from chata.ui import server_manager as sm
from chata.ui.kit import theme
from chata.ui.kit.icons import StatusMark, line_icon

TAB_SIZE = 50
BADGE_SIZE = 13


class NavStack(QWidget):
    """Like a QTabWidget, but the tabs are square icon buttons in a rail and each page has a title."""

    logo_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pages: list[QWidget] = []
        self._titles: list[tuple[str, str]] = []
        self._buttons: list[QToolButton] = []
        self._badges: dict[int, QLabel] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        self.logo = StatusMark()
        self.logo.clicked.connect(self.logo_clicked)
        self.rail = QFrame()
        self.rail.setObjectName("Rail")
        self.rail.setFixedWidth(84)
        self.rail_layout = QVBoxLayout(self.rail)
        self.rail_layout.setContentsMargins(0, 18, 0, 18)
        self.rail_layout.setSpacing(10)
        self.rail_layout.addWidget(self.logo, 0, Qt.AlignmentFlag.AlignHCenter)
        self.rail_layout.addSpacing(8)
        self.rail_layout.addStretch()

        self.title = QLabel()
        self.title.setObjectName("PageTitle")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("PageSub")
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(self.title)
        head.addWidget(self.subtitle, 1)
        self._head = head
        self._actions: dict[int, QWidget] = {}
        self.stack = QStackedWidget()
        self.footer = QLabel()
        self.footer.setObjectName("Footer")
        self.footer.setFixedHeight(44)
        self.footer.setTextFormat(Qt.TextFormat.RichText)

        body = QVBoxLayout()
        body.setContentsMargins(24, 24, 30, 0)
        body.setSpacing(0)
        body.addLayout(head)
        body.addSpacing(16)
        body.addWidget(self.stack, 1)
        body.addSpacing(12)
        body.addWidget(self.footer)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.rail)
        lay.addLayout(body, 1)
        self._group.idClicked.connect(self._pick)

    def addTab(self, page: QWidget, icon: str, label: str, subtitle: str) -> int:
        index = len(self._pages)
        theme.margins_off(page)
        button = QToolButton()
        button.setObjectName("NavTab")
        button.setCheckable(True)
        button.setIcon(line_icon(icon))
        button.setIconSize(QSize(24, 24))
        button.setFixedSize(TAB_SIZE, TAB_SIZE)
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._group.addButton(button, index)
        # keep the buttons above the stretch that pushes nothing below them
        self.rail_layout.insertWidget(self.rail_layout.count() - 1, button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._pages.append(page)
        self._titles.append((label, subtitle))
        self._buttons.append(button)
        self.stack.addWidget(page)
        if index == 0:
            self._pick(0)
        return index

    def set_header_action(self, page: QWidget, action: QWidget) -> None:
        """A control at the right of the title, shown while its page is."""
        index = self._pages.index(page)
        self._actions[index] = action
        self._head.addWidget(action)
        action.setVisible(self.stack.currentIndex() == index)

    def _pick(self, index: int) -> None:
        for at, action in self._actions.items():
            action.setVisible(at == index)
        self._buttons[index].setChecked(True)
        self.stack.setCurrentIndex(index)
        self.title.setText(self._titles[index][0])
        self.subtitle.setText(self._titles[index][1])

    def set_badge(self, page: QWidget, color: str | None, note: str = "") -> None:
        """A dot at the bottom right of the page's icon; `note` says what it means (tooltip and screen readers)."""
        index = self._pages.index(page)
        button, label = self._buttons[index], self._titles[index][0]
        badge = self._badges.get(index)
        if badge is None:
            badge = self._badges[index] = QLabel(button)
            badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            badge.setGeometry(TAB_SIZE - BADGE_SIZE - 7, TAB_SIZE - BADGE_SIZE - 7, BADGE_SIZE, BADGE_SIZE)
        badge.setVisible(color is not None)
        if color:
            badge.setStyleSheet(f"background: {color}; border: 2px solid {theme.BG}; border-radius: {BADGE_SIZE // 2}px;")
        text = f"{label}: {note}" if note else label
        button.setToolTip(text)
        button.setAccessibleName(text)

    def setCurrentWidget(self, page: QWidget) -> None:
        self._pick(self._pages.index(page))

    def currentWidget(self) -> QWidget:
        return self.stack.currentWidget()

    def set_status(self, state: str, text: str) -> None:
        """The footer line and the mark's lamp, both from the server state."""
        color = {sm.RUNNING: theme.OK, sm.STARTING: theme.WARN, sm.FAILED: theme.BAD}.get(state)
        dot = (f'<span style="color:{color}">&#9679;</span>' if color
               else f'<span style="color:{theme.MUTED}">&#9675;</span>')
        self.footer.setText(f"{dot}&nbsp;&nbsp;{html.escape(text)}")
        self.logo.set_state(state)
        self.logo.setToolTip(text)
        self.logo.setAccessibleName(text)
