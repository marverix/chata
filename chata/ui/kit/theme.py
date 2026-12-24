"""The look of the app: palette, font and one Qt style sheet ("Papier": light, monochrome, rounded lines).

Colours are plain constants so the icon painter and the style sheet agree on them. The style sheet needs a
few small images (checkmark, arrow); `install` renders them from the icon set into the cache dir.
"""
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QWidget

INK = "#141516"
MUTED = "#5C5E62"
BG = "#FBFBF8"
PANEL = "#FFFFFF"
LINE = "#E4E3DC"
LINE2 = "#C9C8C0"
HOVER = "#F1F0EA"
OK = "#2E8B57"
WARN = "#C77A12"
BAD = "#C8412F"
BAD_SOFT = "#F8E6E3"  # behind a red icon that interrupts something
BUSY = "#2F6FD0"  # work in progress (an answer being written); amber already means "server starting"

FONT_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "fonts"
FALLBACK_FAMILY = "Sans Serif"


def load_font() -> str:
    """Register the bundled Nunito and return the family to use (a system default if it will not load).

    Static Regular and Bold files, not the variable font: Qt picked wrong weights from it (600 came out as
    ExtraLight, 700 too light), so the style sheet uses only 400 and 700."""
    families: list[str] = []
    for path in sorted(FONT_DIR.glob("Nunito-*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            families += QFontDatabase.applicationFontFamilies(font_id)
    return families[0] if families else FALLBACK_FAMILY


def set_primary(button, primary: bool) -> None:
    """Mark a button as the main action of its page (filled) or not (outlined)."""
    if button.property("primary") != primary:
        button.setProperty("primary", primary)
        button.style().unpolish(button)
        button.style().polish(button)


def set_flag(widget, name: str, value: bool) -> None:
    """A boolean dynamic property that the style sheet can select on (`[name="true"]`)."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def set_tone(button, tone: str) -> None:
    """Fill a button with the server's status colours: "go" (green, starts or picks) or "stop" (red)."""
    if button.property("tone") != tone:
        button.setProperty("tone", tone)
        button.style().unpolish(button)
        button.style().polish(button)


def palette() -> QPalette:
    p = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, BG), (QPalette.ColorRole.WindowText, INK),
        (QPalette.ColorRole.Base, PANEL), (QPalette.ColorRole.AlternateBase, HOVER),
        (QPalette.ColorRole.Text, INK), (QPalette.ColorRole.Button, PANEL),
        (QPalette.ColorRole.ButtonText, INK), (QPalette.ColorRole.ToolTipBase, INK),
        (QPalette.ColorRole.ToolTipText, BG), (QPalette.ColorRole.Highlight, INK),
        (QPalette.ColorRole.HighlightedText, BG), (QPalette.ColorRole.PlaceholderText, MUTED),
        (QPalette.ColorRole.Link, INK),
    ):
        p.setColor(role, QColor(color))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(MUTED))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(MUTED))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(MUTED))
    return p


def stylesheet(images: dict[str, str]) -> str:
    return f"""
#Rail {{ background: {BG}; border-right: 1px solid {LINE}; }}
#NavTab {{ border: 1.5px solid transparent; border-radius: 14px; background: transparent; padding: 0; }}
#NavTab:hover {{ background: {HOVER}; }}
#NavTab:checked {{ background: {PANEL}; border-color: {INK}; }}
#NavTab:focus {{ border-color: {MUTED}; }}
#Logo {{ border: 0; background: transparent; border-radius: 22px; }}
#PageTitle {{ font-size: 24px; font-weight: 700; }}
#PageSub, #Footer {{ color: {MUTED}; }}
#Footer {{ border-top: 1px solid {LINE}; font-size: 13px; }}
#Banner {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 14px; }}

#Card, #ModelRow {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 16px; }}
#Attachment {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 14px; }}
#Row {{ border: 0; border-top: 1px solid {LINE}; background: transparent; }}
#Row[first="true"] {{ border-top: 0; }}
#CardTitle {{ font-size: 15px; font-weight: 700; }}
#Muted, #Meta {{ color: {MUTED}; }}
#Meta {{ font-size: 13px; }}
#Name {{ font-weight: 700; }}
#SectionTitle {{ color: {MUTED}; font-weight: 700; font-size: 13px; }}
#ModelIcon {{ border: 1.5px solid {LINE2}; border-radius: 14px; background: transparent; }}
QScrollArea, #Plain {{ background: transparent; border: 0; }}
QPushButton#Chip {{ min-height: 34px; padding: 0 14px; color: {MUTED}; }}
QPushButton#Chip:checked {{ border-color: {INK}; color: {INK}; background: {HOVER}; }}
QPushButton#IconBtn {{ min-width: 38px; max-width: 38px; padding: 0; }}
#Attachment QPushButton#IconBtn {{ min-width: 28px; max-width: 28px; min-height: 28px; max-height: 28px; border-radius: 10px; }}
QPushButton#SendBtn {{ min-width: 42px; max-width: 42px; padding: 0; }}
QPushButton#NewChat {{ text-align: center; }}
/* The bottom row of the chat: every control 46 px high in total (the border counts, so 42 + 2 * 2). */
QPushButton[composer="true"], QPushButton#Chip[composer="true"], QPushButton#IconBtn[composer="true"],
QPushButton#SendBtn {{ min-height: 42px; max-height: 42px; }}
/* While a reply is written the send button stops it. */
QPushButton#SendBtn[halt="true"] {{ background: {BAD_SOFT}; border-color: {BAD_SOFT}; }}
QPushButton#SendBtn[halt="true"]:hover {{ border-color: {BAD}; }}
QPushButton#SendBtn[halt="true"]:disabled {{ background: {LINE}; border-color: {LINE}; }}
QPushButton#IconBtn[composer="true"] {{ min-width: 42px; max-width: 42px; }}
QPushButton#IconBtn[on="true"] {{ border-color: {INK}; background: {HOVER}; }}
#MenuTitle {{ color: {MUTED}; font-weight: 700; font-size: 13px; padding: 8px 14px 4px 14px; }}
#MenuCheck {{ padding: 8px 14px; }}
#MenuCheck:hover {{ background: {HOVER}; }}
QPushButton#MenuLink {{ border: 0; border-radius: 0; background: transparent; text-align: left; padding: 8px 14px; }}
QPushButton#MenuLink:hover {{ background: {HOVER}; }}
QPlainTextEdit[composer="true"] {{ padding: 4px 10px; }}

QScrollArea#Transcript {{ background: {PANEL}; border: 1.5px solid {LINE}; border-radius: 14px; }}
#UserBubble {{ background: {HOVER}; border: 1px solid {LINE}; border-radius: 18px; }}
#ModelBubble {{ background: {BG}; border: 1px solid {LINE}; border-radius: 18px; }}
QPushButton#Disclosure {{ min-height: 0; padding: 0; border: 0; background: transparent; color: {MUTED};
    font-weight: 400; text-align: left; }}
QPushButton#Disclosure:hover, QPushButton#Disclosure:focus {{ color: {INK}; }}

QSpinBox {{ background: {PANEL}; border: 1.5px solid {LINE2}; border-radius: 14px; min-height: 38px; padding: 0 12px; }}
QSpinBox:focus {{ border-color: {INK}; }}
QSpinBox:disabled {{ background: {BG}; color: {MUTED}; border-color: {LINE}; }}
QRadioButton {{ spacing: 9px; }}
QRadioButton::indicator {{ width: 18px; height: 18px; border: 1.5px solid {LINE2}; border-radius: 10px; background: {PANEL}; }}
QRadioButton::indicator:hover {{ border-color: {INK}; }}
QRadioButton::indicator:checked {{ width: 9px; height: 9px; border: 6px solid {INK}; }}
#Warning {{ color: {BAD}; }}

QPushButton {{ min-height: 38px; padding: 0 16px; border: 1.5px solid {LINE2}; border-radius: 14px;
    background: transparent; font-weight: 700; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton:focus {{ border-color: {INK}; }}
QPushButton:disabled {{ color: {MUTED}; border-color: {LINE}; background: transparent; }}
QPushButton[primary="true"] {{ background: {INK}; border-color: {INK}; color: {BG}; }}
QPushButton[primary="true"]:hover {{ background: #2C2D30; border-color: #2C2D30; }}
QPushButton[primary="true"]:disabled {{ background: {LINE2}; border-color: {LINE2}; color: {PANEL}; }}
QPushButton[tone="go"] {{ background: {OK}; border-color: {OK}; color: {BG}; }}
QPushButton[tone="go"]:hover {{ background: #267A4B; border-color: #267A4B; }}
QPushButton[tone="stop"] {{ background: {BAD}; border-color: {BAD}; color: {BG}; }}
QPushButton[tone="stop"]:hover {{ background: #B03828; border-color: #B03828; }}
QPushButton[tone="go"]:focus, QPushButton[tone="stop"]:focus {{ border-color: {INK}; }}
QPushButton[tone="go"]:disabled, QPushButton[tone="stop"]:disabled {{ background: {LINE2}; border-color: {LINE2};
    color: {PANEL}; }}

QLineEdit, QPlainTextEdit, QTextBrowser, QComboBox, QListWidget, QTableWidget {{
    background: {PANEL}; border: 1.5px solid {LINE2}; border-radius: 14px; selection-background-color: {INK};
    selection-color: {BG}; }}
QLineEdit {{ min-height: 38px; padding: 0 12px; }}
QPlainTextEdit {{ padding: 8px 10px; }}
QTextBrowser {{ padding: 10px 14px; border-color: {LINE}; }}
QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {INK}; }}
QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {{ background: {BG}; color: {MUTED}; border-color: {LINE}; }}

QComboBox {{ min-height: 38px; padding: 0 12px; }}
QComboBox:focus {{ border-color: {INK}; }}
QComboBox::drop-down {{ border: 0; width: 30px; }}
QComboBox::down-arrow {{ image: url({images['chevron']}); width: 16px; height: 16px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE2}; border-radius: 10px; padding: 4px;
    selection-background-color: {HOVER}; selection-color: {INK}; outline: 0; }}

QGroupBox {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 16px; margin-top: 0; padding: 46px 18px 16px 18px; }}
QGroupBox {{ font-weight: 700; }}
QGroupBox QLabel, QGroupBox QCheckBox, QGroupBox QLineEdit, QGroupBox QComboBox {{ font-weight: 400; }}
QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left; left: 18px; top: 14px; font-weight: 700;
    font-size: 15px; }}

QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{ width: 20px; height: 20px; border: 1.5px solid {LINE2}; border-radius: 7px; background: {PANEL}; }}
QCheckBox::indicator:hover {{ border-color: {INK}; }}
QCheckBox::indicator:checked {{ background: {INK}; border-color: {INK}; image: url({images['check']}); }}

QProgressBar {{ border: 0; border-radius: 3px; background: {LINE}; min-height: 6px; max-height: 6px; color: transparent; }}
QProgressBar::chunk {{ background: {INK}; border-radius: 3px; }}

QTableWidget {{ gridline-color: transparent; outline: 0; border-color: {LINE}; }}
QTableWidget::item {{ padding: 6px 10px; border-bottom: 1px solid {LINE}; }}
QTableWidget::item:selected {{ background: {HOVER}; color: {INK}; }}
QHeaderView::section {{ background: transparent; border: 0; border-bottom: 1px solid {LINE}; padding: 9px 10px;
    font-weight: 700; color: {MUTED}; text-align: left; }}
QTableCornerButton::section {{ background: transparent; border: 0; }}

QListWidget {{ background: transparent; border: 0; outline: 0; }}
QListWidget::item {{ padding: 9px 12px; border: 1.5px solid transparent; border-radius: 14px; color: {MUTED}; }}
QListWidget::item:hover {{ background: {HOVER}; }}
QListWidget::item:selected {{ background: {PANEL}; border-color: {LINE}; color: {INK}; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle {{ background: {LINE2}; border-radius: 4px; min-height: 36px; min-width: 36px; }}
QScrollBar::handle:hover {{ background: {MUTED}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: 0;
    width: 0; height: 0; }}

QSplitter::handle {{ background: transparent; width: 14px; }}
QToolTip {{ background: {INK}; color: {BG}; border: 0; border-radius: 8px; padding: 6px 10px; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE2}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 7px 20px; border-radius: 8px; }}
QMenu::item:selected {{ background: {HOVER}; color: {INK}; }}
QMenu::item:disabled {{ color: {MUTED}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 6px 8px; }}
"""


def install(app: QApplication) -> None:
    """Fusion style (the same on every platform), the palette, the font and the style sheet."""
    from chata.core import paths
    from chata.ui.kit import icons

    app.setStyle("Fusion")
    app.setPalette(palette())
    font = QFont(load_font())
    font.setPixelSize(14)
    app.setFont(font)
    app.setStyleSheet(stylesheet(icons.write_style_images(paths.ui_cache_dir())))


def margins_off(page: QWidget) -> None:
    """Pages bring their own outer margin; the window provides it now."""
    if page.layout() is not None:
        page.layout().setContentsMargins(0, 0, 0, 0)
