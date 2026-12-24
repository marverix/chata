"""Line icons, the Chata mark with its status light, and the app/tray icon.

Every icon is a stroked outline on a 24x24 grid, no fills; the one exception is the little window of the
mark, which is a lamp: lit in the colour of the server state (green running, pulsing amber starting, red
failed) and an empty ring when the server is stopped.
"""
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton

from chata.ui import server_manager as sm
from chata.ui.kit import theme

PATHS = {
    "home": '<rect x="5" y="5" width="14" height="14" rx="3.5"/><rect x="9.5" y="9.5" width="5" height="5" rx="1.2"/>'
            '<path d="M9 2.5v2.5M15 2.5v2.5M9 19v2.5M15 19v2.5M2.5 9H5M2.5 15H5M19 9h2.5M19 15h2.5"/>',
    "models": '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9L12 3Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
    "chat": '<path d="M6 4.5h12A2.5 2.5 0 0 1 20.5 7v8a2.5 2.5 0 0 1-2.5 2.5h-6l-4.5 3.5v-3.5H6A2.5 2.5 0 0 1 3.5 15V7A2.5 2.5 0 0 1 6 4.5Z"/>'
            '<path d="M8 9.5h8M8 13h5"/>',
    "settings": '<path d="M3.5 7h9M18.5 7h2M3.5 17h2M11.5 17h9"/><circle cx="15.5" cy="7" r="3"/><circle cx="8.5" cy="17" r="3"/>',
    "chevron": '<path d="m6 9 6 6 6-6"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "play": '<path d="M8 5.5v13l10.5-6.5L8 5.5Z"/>',
    "download": '<path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5M5 19.5h14"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.4 3.7 5.2 3.7 8.5s-1.2 6.1-3.7 8.5'
             'c-2.5-2.4-3.7-5.2-3.7-8.5S9.5 5.9 12 3.5Z"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2.5" fill="{color}"/>',
    "send": '<path d="M21 3 10.5 13.5M21 3l-6.5 18-4-7.5L3 9.5 21 3Z"/>',
    "clip": '<path d="m20 11-8.3 8.3a5 5 0 0 1-7-7l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8"/>',
    "close": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "trash": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 11.6a1.6 1.6 0 0 0 1.6 1.4h6.2a1.6 1.6 0 0 0 1.6-1.4L17.5 7M10 11v5M14 11v5"/>',
    "tools": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.8-3.8a6 6 0 0 1-7.9 7.9l-6.9 6.9a2.1 2.1 0 0 1-3-3l6.9-6.9a6 6 0 0 1 7.9-7.9l-3.8 3.8Z"/>',
    "file": '<path d="M6 3h8l4.5 4.5V21H6ZM14 3v4.5h4.5M9 13h6M9 16.5h6"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4.5 20c.8-4 3.8-6 7.5-6s6.7 2 7.5 6"/>',
    "text_size": '<path d="M3 7.5V5h12v2.5M9 5v14M6.5 19h5M14 13.5V12h7v1.5M17.5 12v7M16 19h3"/>',
    "more": '<circle cx="5.5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18.5" cy="12" r="1"/>',
}
# The outline of the mark (a house-shaped tag); the window in the middle is drawn separately.
MARK = ('<path d="M12 3.2c.6 0 1.1.2 1.5.6l5 5c.4.4.6.9.6 1.5V16a3.5 3.5 0 0 1-3.5 3.5H8.4A3.5 3.5 0 0 1 5 16'
        'v-5.7c0-.6.2-1.1.6-1.5l5-5c.4-.4.9-.6 1.4-.6Z"/>')
LAMP_R = 2.2
STATE_COLORS = {sm.RUNNING: theme.OK, sm.STARTING: theme.WARN, sm.FAILED: theme.BAD}


def _svg(body: str, color: str, width: float = 1.75) -> QSvgRenderer:
    doc = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    return QSvgRenderer(QByteArray(doc.encode()))


def pixmap(name: str, color: str, size: int, scale: float = 2.0) -> QPixmap:
    pm = QPixmap(int(size * scale), int(size * scale))
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    _svg(PATHS[name].replace("{color}", color), color).render(p, QRectF(0, 0, size, size))  # filled shapes
    p.end()
    return pm


def icon(name: str, color: str = theme.INK) -> QIcon:
    """A single-colour icon for a button (use `theme.BG` on a filled primary button)."""
    return QIcon(pixmap(name, color, 24))


def model_logo(repo_id: str, size: int = 42, scale: float = 2.0) -> QPixmap | None:
    """The logo of a model's family as a rounded tile, or None when we have none."""
    from chata.models import families

    path = families.icon_path(repo_id)
    if path is None:
        return None
    logo = QPixmap(str(path))
    if logo.isNull():
        return None
    px = int(size * scale)
    pm = QPixmap(px, px)
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    tile = QRectF(0, 0, size, size)
    clip = QPainterPath()
    clip.addRoundedRect(tile, 14, 14)
    p.setClipPath(clip)
    p.drawPixmap(tile, logo, QRectF(logo.rect()))
    p.setClipping(False)
    p.setPen(QPen(QColor(theme.LINE), 1.5))  # the same hairline the other tiles have
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(tile.adjusted(0.75, 0.75, -0.75, -0.75), 13.5, 13.5)
    p.end()
    return pm


def line_icon(name: str, color: str = theme.MUTED, active: str = theme.INK) -> QIcon:
    """Muted while idle, ink when hovered or when its (checkable) button is on."""
    icon = QIcon()
    for mode, state, tint in (
        (QIcon.Mode.Normal, QIcon.State.Off, color), (QIcon.Mode.Active, QIcon.State.Off, active),
        (QIcon.Mode.Normal, QIcon.State.On, active), (QIcon.Mode.Active, QIcon.State.On, active),
    ):
        icon.addPixmap(pixmap(name, tint, 24), mode, state)
    return icon


def write_style_images(folder: Path) -> dict[str, str]:
    """PNG files for the style sheet (`image: url(...)`); returns name -> forward-slash path."""
    out = {}
    for name, color in (("chevron", theme.MUTED), ("check", theme.BG)):
        path = folder / f"{name}.png"
        pixmap(name, color, 16, 2.0).save(str(path), "PNG")
        out[name] = path.as_posix()
    return out


def paint_mark(p: QPainter, rect: QRectF, state: str, ink: str = theme.INK, pulse: float = 1.0) -> None:
    """The mark with its lamp. `pulse` (0..1) dims the lamp while the server is starting."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    _svg(MARK, ink).render(p, rect)
    scale = rect.width() / 24
    centre = QPointF(rect.x() + 12 * scale, rect.y() + 12 * scale)
    color = STATE_COLORS.get(state)
    if color is None:  # stopped: an empty window
        p.setPen(QPen(QColor(ink), 1.75 * scale))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(centre, LAMP_R * scale, LAMP_R * scale)
    else:
        lit = QColor(color)
        glow = QRadialGradient(centre, 9 * scale)
        for stop, alpha in ((0.0, 0.62), (0.3, 0.34), (1.0, 0.0)):
            c = QColor(lit)
            c.setAlphaF(alpha * pulse)
            glow.setColorAt(stop, c)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(centre, 9 * scale, 9 * scale)
        lamp = QColor(lit)
        lamp.setAlphaF(0.35 + 0.65 * pulse)
        p.setPen(QPen(lamp, 1.75 * scale))
        p.setBrush(lamp)
        p.drawEllipse(centre, LAMP_R * scale, LAMP_R * scale)
    p.restore()


def app_icon(state: str = sm.STOPPED) -> QIcon:
    """Window and tray icon: the mark on a light tile (readable on dark and light panels alike)."""
    icon = QIcon()
    for size in (24, 32, 48, 64, 128):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tile = QRectF(0.5, 0.5, size - 1, size - 1)
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.setBrush(QColor(theme.BG))
        p.drawRoundedRect(tile, size * 0.24, size * 0.24)
        inset = size * 0.12
        paint_mark(p, QRectF(inset, inset, size - 2 * inset, size - 2 * inset), state)
        p.end()
        icon.addPixmap(pm)
    return icon


class StatusMark(QAbstractButton):
    """The mark as a button; its window shows the server state, pulsing while the server starts."""

    SIZE = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Logo")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(QSize(44, 44))
        self.state, self._pulse, self._keyboard_focus = sm.STOPPED, 1.0, False
        self._anim = QVariantAnimation(self, startValue=0.0, endValue=0.0, duration=1400)
        self._anim.setKeyValueAt(0.5, 1.0)  # lit at the middle, dim at both ends: a smooth pulse
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)

    def focusInEvent(self, event) -> None:
        # A ring only for keyboard users; a mouse click would leave it stuck on the logo.
        self._keyboard_focus = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(event)

    def set_state(self, state: str) -> None:
        self.state = state
        self._pulse = 1.0
        if state == sm.STARTING:
            self._anim.start()
        else:
            self._anim.stop()
        self.update()

    def _tick(self, value) -> None:
        self._pulse = 0.25 + 0.75 * float(value)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        side = self.SIZE
        paint_mark(p, QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side), self.state,
                   pulse=self._pulse)
        if self.hasFocus() and self._keyboard_focus:
            p.setPen(QPen(QColor(theme.INK), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 14, 14)
        p.end()
