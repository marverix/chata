from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF

from chata import server_manager as sm

STATE_COLORS = {
    sm.RUNNING: "#2ea043",
    sm.STARTING: "#d29922",
    sm.FAILED: "#da3633",
    sm.STOPPED: "#8b949e",
}


def app_icon(state: str = sm.STOPPED) -> QIcon:
    """A little hut (chata) with a state dot: green running, amber starting, red failed, grey stopped."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#c9803a"))
    p.drawPolygon(QPolygonF([QPointF(32, 6), QPointF(60, 30), QPointF(4, 30)]))  # roof
    p.setBrush(QColor("#8a5a2b"))
    p.drawRect(12, 30, 40, 26)  # walls
    p.setBrush(QColor("#f2d9a8"))
    p.drawRect(28, 38, 10, 18)  # door
    p.setBrush(QColor(STATE_COLORS.get(state, STATE_COLORS[sm.STOPPED])))
    p.setPen(QColor("white"))
    p.drawEllipse(40, 40, 20, 20)  # state dot
    p.end()
    return QIcon(pm)
