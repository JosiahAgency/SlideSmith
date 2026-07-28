"""Application theme: a calm, modern light/dark palette built around a soft
indigo accent, paired with a friendly geometric font system (Poppins for
headings, Nunito for body/controls). Fonts are bundled under gui/assets/fonts
so the look is identical regardless of what's installed on the machine.
"""
import os

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap

FONTS_DIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")

HEADING_FONT = "Poppins"
BODY_FONT = "Nunito"

LIGHT = {
    "bg_primary": "#F5F4FC",
    "bg_surface": "#FFFFFF",
    "bg_surface_alt": "#F1EFFA",
    "bg_elevated": "#E9E5FA",
    "fg_primary": "#241F38",
    "fg_secondary": "#645F7C",
    "fg_muted": "#928DA8",
    "accent_primary": "#5B4FE8",
    "accent_secondary": "#8477F2",
    "accent_soft": "#EAE7FC",
    "accent_text_on": "#FFFFFF",
    "success": "#189A6C",
    "danger": "#E1454E",
    "warning": "#B8720C",
    "border": "#E4E0F4",
    "border_strong": "#D2CBEC",
    "hues": {
        "blue": {"tint": "#E4EEFC", "ink": "#2F6FE0"},
        "violet": {"tint": "#EAE7FC", "ink": "#5B4FE8"},
        "teal": {"tint": "#E1F5EE", "ink": "#189A6C"},
        "amber": {"tint": "#FBEDD9", "ink": "#B8720C"},
        "rose": {"tint": "#FBE3E5", "ink": "#E1454E"},
    },
}

DARK = {
    "bg_primary": "#141223",
    "bg_surface": "#1D1A30",
    "bg_surface_alt": "#252039",
    "bg_elevated": "#2E2848",
    "fg_primary": "#F4F2FB",
    "fg_secondary": "#B7B1CF",
    "fg_muted": "#8981A4",
    "accent_primary": "#8B7DF8",
    "accent_secondary": "#A79CFB",
    "accent_soft": "#342D57",
    "accent_text_on": "#161225",
    "success": "#3FD397",
    "danger": "#F17179",
    "warning": "#E7A94C",
    "border": "#332D51",
    "border_strong": "#453C6E",
    "hues": {
        "blue": {"tint": "#1E2C47", "ink": "#6FA0FF"},
        "violet": {"tint": "#342D57", "ink": "#8B7DF8"},
        "teal": {"tint": "#173229", "ink": "#3FD397"},
        "amber": {"tint": "#3A2C14", "ink": "#E7A94C"},
        "rose": {"tint": "#3A1E22", "ink": "#F17179"},
    },
}

MODES = {"light": LIGHT, "dark": DARK}

_fonts_loaded = False


def load_fonts():
    """Register the bundled Poppins/Nunito weight files once per process.
    Idempotent -- safe to call more than once (e.g. from tests)."""
    global _fonts_loaded
    if _fonts_loaded:
        return
    if os.path.isdir(FONTS_DIR):
        for name in sorted(os.listdir(FONTS_DIR)):
            if name.lower().endswith(".ttf"):
                QFontDatabase.addApplicationFont(os.path.join(FONTS_DIR, name))
    _fonts_loaded = True


def tokens_for(mode):
    return MODES.get(mode, LIGHT)


def render_icon_badge(emoji, tokens, hue, size=30):
    """Paint an emoji glyph centered in a soft tinted circle and return it as
    a QIcon -- a static QPixmap render, not a QGraphicsEffect, so it carries
    none of the resize-related risk those caused earlier."""
    tint = tokens["hues"][hue]["tint"]
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(tint))
    painter.drawEllipse(QRectF(0, 0, size, size))
    font = QFont()
    font.setPointSizeF(size * 0.5)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, emoji)
    painter.end()
    return QIcon(pixmap)


def _hue_blocks(t):
    """Per-hue QSS for statTile frames and the stage badge -- generated in a
    loop instead of hand-repeated so adding/adjusting a hue only touches the
    token tables above."""
    blocks = []
    for hue, colors in t["hues"].items():
        blocks.append(f"""
QFrame#statTile[hue="{hue}"] {{
    background: {colors["tint"]};
    border: 1px solid {colors["tint"]};
    border-radius: 16px;
}}

QLabel#stageBadge[hue="{hue}"] {{
    background: {colors["ink"]};
}}
""")
    return "\n".join(blocks)


def build_stylesheet(tokens):
    t = tokens
    return f"""
{_hue_blocks(t)}
QWidget {{
    color: {t["fg_primary"]};
    font-size: 13px;
    font-family: "{BODY_FONT}", "Segoe UI", sans-serif;
}}

QMainWindow, QWidget#appShell, QStackedWidget {{
    background: {t["bg_primary"]};
}}

QLabel {{
    background: transparent;
}}

QFrame#sideNav {{
    background: {t["bg_surface"]};
    border: 1px solid {t["border"]};
    border-bottom: 2px solid {t["border_strong"]};
    border-radius: 18px;
}}

QFrame#topBar, QFrame#statusBar {{
    background: {t["bg_surface"]};
    border: 1px solid {t["border"]};
    border-bottom: 2px solid {t["border_strong"]};
    border-radius: 16px;
}}

QFrame#card {{
    background: {t["bg_surface"]};
    border: 1px solid {t["border"]};
    border-bottom: 2px solid {t["border_strong"]};
    border-radius: 16px;
}}

QLabel#brandMark {{
    font-family: "{HEADING_FONT}";
    font-size: 22px;
    font-weight: 800;
    color: {t["accent_primary"]};
}}

QLabel#brandSubtitle {{
    color: {t["fg_secondary"]};
}}

QLabel#stageBadge {{
    font-family: "{HEADING_FONT}";
    color: {t["accent_text_on"]};
    font-weight: 700;
    padding: 6px 14px;
    border: none;
    border-radius: 12px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {t["accent_primary"]}, stop:1 {t["accent_secondary"]});
}}

QLabel#titleXL {{
    font-family: "{HEADING_FONT}";
    font-size: 26px;
    font-weight: 800;
}}

QLabel#titleLG {{
    font-family: "{HEADING_FONT}";
    font-size: 17px;
    font-weight: 700;
}}

QLabel#muted {{
    color: {t["fg_secondary"]};
}}

QLabel#tinyMuted {{
    color: {t["fg_muted"]};
    font-size: 11px;
}}

QLabel#statNumber {{
    font-family: "{HEADING_FONT}";
    font-size: 25px;
    font-weight: 800;
}}

QLabel#statLabel {{
    color: {t["fg_secondary"]};
    font-weight: 700;
    font-size: 12px;
}}

QLabel#greeting {{
    color: {t["fg_secondary"]};
    font-weight: 700;
}}

QPushButton {{
    background: {t["bg_elevated"]};
    border: 1px solid {t["border"]};
    border-radius: 20px;
    padding: 9px 16px;
    color: {t["fg_primary"]};
    font-weight: 700;
}}

QPushButton:hover {{
    background: {t["accent_soft"]};
    border-color: {t["accent_secondary"]};
}}

QPushButton:pressed {{
    background: {t["accent_soft"]};
}}

QPushButton:disabled {{
    color: {t["fg_muted"]};
    background: {t["bg_surface_alt"]};
    border-color: {t["border"]};
}}

QPushButton#accentButton {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {t["accent_primary"]}, stop:1 {t["accent_secondary"]});
    border: none;
    font-weight: 800;
    color: {t["accent_text_on"]};
    padding: 10px 20px;
}}

QPushButton#accentButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {t["accent_secondary"]}, stop:1 {t["accent_primary"]});
}}

QPushButton#accentButton:disabled {{
    background: {t["bg_surface_alt"]};
    color: {t["fg_muted"]};
}}

QPushButton#ghostButton {{
    background: transparent;
    border: 1px solid {t["border"]};
}}

QPushButton#ghostButton:hover {{
    border-color: {t["accent_secondary"]};
    color: {t["accent_primary"]};
}}

QPushButton#themeToggle {{
    border-radius: 16px;
    padding: 6px 14px;
    font-size: 15px;
}}

QPushButton#navButton {{
    text-align: left;
    border-radius: 12px;
    padding: 11px 14px;
    background: transparent;
    border: 1px solid transparent;
    color: {t["fg_secondary"]};
    font-weight: 700;
}}

QPushButton#navButton:hover {{
    background: {t["bg_surface_alt"]};
}}

QPushButton#navButton[active="true"] {{
    background: {t["accent_soft"]};
    border: 1px solid {t["accent_secondary"]};
    color: {t["accent_primary"]};
}}

QLineEdit, QComboBox, QPlainTextEdit, QListWidget, QTableWidget, QSpinBox, QDoubleSpinBox, QFontComboBox {{
    background: {t["bg_surface_alt"]};
    border: 1px solid {t["border"]};
    border-radius: 12px;
    padding: 7px;
    selection-background-color: {t["accent_primary"]};
    selection-color: {t["accent_text_on"]};
}}

QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QListWidget:focus, QTableWidget:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QFontComboBox:focus {{
    border: 1px solid {t["accent_primary"]};
}}

QLineEdit:read-only {{
    color: {t["fg_secondary"]};
}}

QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    border: none;
}}

QComboBox QAbstractItemView {{
    background: {t["bg_surface_alt"]};
    border: 1px solid {t["border"]};
    selection-background-color: {t["accent_soft"]};
    selection-color: {t["fg_primary"]};
}}

QHeaderView {{
    background: {t["bg_surface_alt"]};
    border: none;
}}

QHeaderView::section {{
    background: {t["bg_surface_alt"]};
    color: {t["fg_secondary"]};
    border: none;
    border-bottom: 1px solid {t["border"]};
    padding: 8px 6px;
    font-weight: 700;
}}

QHeaderView::section:horizontal {{
    border-right: 1px solid {t["border"]};
}}

QTableCornerButton::section {{
    background: {t["bg_surface_alt"]};
    border: none;
    border-bottom: 1px solid {t["border"]};
}}

QTableWidget {{
    background: {t["bg_surface"]};
    border: 1px solid {t["border"]};
    border-radius: 12px;
    gridline-color: {t["border"]};
}}

QTableWidget::item:selected {{
    background: {t["accent_soft"]};
    color: {t["fg_primary"]};
}}

QCheckBox {{
    spacing: 8px;
}}

QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1.5px solid {t["border"]};
    background: {t["bg_surface_alt"]};
}}

QCheckBox::indicator:checked {{
    background: {t["accent_primary"]};
    border-color: {t["accent_primary"]};
}}

QProgressBar {{
    background: {t["bg_surface_alt"]};
    border: 1px solid {t["border"]};
    border-radius: 9px;
    text-align: center;
    min-height: 14px;
}}

QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {t["accent_primary"]}, stop:1 {t["accent_secondary"]});
    border-radius: 8px;
}}

QGroupBox {{
    border: 1px solid {t["border"]};
    border-radius: 14px;
    margin-top: 14px;
    padding-top: 10px;
    font-family: "{HEADING_FONT}";
    font-weight: 700;
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: {t["accent_primary"]};
}}

QSplitter::handle {{
    background: {t["border"]};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 12px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {t["fg_muted"]};
    border-radius: 6px;
    min-height: 20px;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QToolTip {{
    background: {t["bg_elevated"]};
    color: {t["fg_primary"]};
    border: 1px solid {t["border"]};
    padding: 4px 6px;
    border-radius: 6px;
}}
"""


def apply_theme(app, mode="light"):
    load_fonts()
    tokens = tokens_for(mode)
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(tokens["bg_primary"]))
    palette.setColor(QPalette.WindowText, QColor(tokens["fg_primary"]))
    palette.setColor(QPalette.Base, QColor(tokens["bg_surface_alt"]))
    palette.setColor(QPalette.AlternateBase, QColor(tokens["bg_surface"]))
    palette.setColor(QPalette.Text, QColor(tokens["fg_primary"]))
    palette.setColor(QPalette.Button, QColor(tokens["bg_elevated"]))
    palette.setColor(QPalette.ButtonText, QColor(tokens["fg_primary"]))
    palette.setColor(QPalette.Highlight, QColor(tokens["accent_primary"]))
    palette.setColor(QPalette.HighlightedText, QColor(tokens["accent_text_on"]))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet(tokens))
    return tokens
