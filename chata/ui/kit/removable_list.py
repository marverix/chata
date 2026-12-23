"""A list whose rows show a small trash can on the right while the pointer is over them."""
from PySide6.QtCore import QEvent, QRect, Qt, Signal
from PySide6.QtGui import QCursor, QFontMetrics
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from chata.ui.kit import icons, theme

ICON = 16
ICON_AREA = 34  # what the text leaves free on the right: the icon and the room around it


def icon_rect(row: QRect) -> QRect:
    """Where the trash can sits in a row (also the click target, a little larger than the drawing)."""
    return QRect(row.right() - ICON_AREA + 8, row.center().y() - ICON // 2, ICON, ICON)


class _Delegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        # A row is as wide as the list, never as its title: a wider one puts the trash can out of sight.
        size = super().sizeHint(option, index)
        size.setWidth(0)
        return size

    def paint(self, painter, option, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget = option.widget
        style = widget.style()
        text_rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, widget)
        opt.text = QFontMetrics(opt.font).elidedText(opt.text, Qt.TextElideMode.ElideRight, text_rect.width() - ICON_AREA)
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        if option.state & QStyle.StateFlag.State_MouseOver:
            target = icon_rect(option.rect)
            over = target.adjusted(-6, -6, 6, 6).contains(widget.viewport().mapFromGlobal(QCursor.pos()))
            painter.drawPixmap(target, icons.pixmap("trash", theme.BAD if over else theme.MUTED, ICON))


class RemovableList(QListWidget):
    remove_requested = Signal(object)  # the QListWidgetItem whose trash can was clicked

    def __init__(self):
        super().__init__()
        self.setItemDelegate(_Delegate(self))
        self.setMouseTracking(True)  # the icon changes colour under the pointer
        self._on_icon = False

    def _icon_item(self, pos) -> QListWidgetItem | None:
        item = self.itemAt(pos)
        if item and icon_rect(self.visualItemRect(item)).adjusted(-6, -6, 6, 6).contains(pos):
            return item
        return None

    def mouseMoveEvent(self, event) -> None:
        self.viewport().update()
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if self._icon_item(event.position().toPoint())
                                  else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._on_icon = self._icon_item(event.position().toPoint()) is not None
        if not self._on_icon:  # a click on the trash can must not select the row
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        item = self._icon_item(event.position().toPoint())
        if self._on_icon and item:
            self._on_icon = False
            self.remove_requested.emit(item)
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.viewport().update()
        super().leaveEvent(event)
