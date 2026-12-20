"""Visual language for the desktop pet and its companion panel."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache

from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PyQt6.QtWidgets import QApplication

BG_TOP = "#17121F"
BG_BOTTOM = "#271A32"
TEXT = "#F8F2FC"
MUTED = "#B1A2C1"
DIM = "#837493"
ACCENT = "#FF8FB1"
ACCENT_SOFT = "#FFC3D5"
ACCENT_2 = "#B796FF"
ACCENT_3 = "#8BE0D1"
GOLD = "#FFD46E"
CORAL = "#FF9A8B"
SUCCESS = "#8BE0B6"
WARNING = "#FFC86B"
DANGER = "#FF7F91"

SANS_FALLBACKS = [
    "Noto Sans CJK SC",
    "Noto Sans SC",
    "Source Han Sans SC",
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "PingFang SC",
    "WenQuanYi Micro Hei",
    "Segoe UI",
    "Ubuntu",
    "DejaVu Sans",
]

MONO_FALLBACKS = [
    "JetBrains Mono",
    "Cascadia Mono",
    "SF Mono",
    "Consolas",
    "DejaVu Sans Mono",
    "Liberation Mono",
    "Noto Sans Mono",
    "Courier New",
]


def qcolor(value: str, alpha: int = 255) -> QColor:
    result = QColor(value)
    result.setAlpha(alpha)
    return result


def mix_color(start: str | QColor, end: str | QColor, amount: float) -> QColor:
    """Linearly interpolate two colors; amount 0 returns start."""

    amount = max(0.0, min(1.0, float(amount)))
    first = QColor(start)
    second = QColor(end)
    return QColor(
        round(first.red() + (second.red() - first.red()) * amount),
        round(first.green() + (second.green() - first.green()) * amount),
        round(first.blue() + (second.blue() - first.blue()) * amount),
        round(first.alpha() + (second.alpha() - first.alpha()) * amount),
    )


def daylight_factor(moment: datetime | None = None) -> float:
    """Return 0 at night and 1 in full daylight with smooth dawn/dusk ramps."""

    now = moment or datetime.now()
    minutes = now.hour * 60 + now.minute + now.second / 60.0

    def smoothstep(start: float, end: float, value: float) -> float:
        t = max(0.0, min(1.0, (value - start) / (end - start)))
        return t * t * (3.0 - 2.0 * t)

    dawn = smoothstep(5 * 60 + 30, 7 * 60 + 30, minutes)
    dusk = 1.0 - smoothstep(16 * 60 + 30, 20 * 60, minutes)
    return max(0.0, min(1.0, dawn * dusk))


@lru_cache(maxsize=2)
def _font_family(mono: bool) -> str:
    available = set(QFontDatabase.families())
    for candidate in MONO_FALLBACKS if mono else SANS_FALLBACKS:
        if candidate in available:
            return candidate
    fallback = QFont().defaultFamily()
    return fallback or "Sans Serif"


def make_font(
    pixel_size: int,
    weight: QFont.Weight = QFont.Weight.Normal,
    *,
    mono: bool = False,
    letter_spacing: float = 0.0,
) -> QFont:
    font = QFont(_font_family(mono))
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    if letter_spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, letter_spacing)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


APP_STYLESHEET = """
QWidget {
    color: #F8F2FC;
}
QWidget#PetWindow, QWidget#SpeechBubble {
    background: transparent;
}
QLabel {
    background: transparent;
}
QLabel#panelTitle {
    font-size: 19px;
    font-weight: 700;
}
QLabel#panelSubtitle {
    color: #B1A2C1;
    font-size: 12px;
}
QLabel#pageTitle {
    font-size: 17px;
    font-weight: 700;
}
QLabel#sectionTitle {
    font-size: 14px;
    font-weight: 700;
}
QLabel#muted {
    color: #B1A2C1;
    font-size: 12px;
}
QLabel#tiny {
    color: #8F7FA1;
    font-size: 11px;
}
QLabel#bigDigits {
    font-size: 38px;
    font-weight: 700;
}
QLabel#statValue {
    font-size: 19px;
    font-weight: 700;
}
QLabel#statLabel {
    color: #A393B3;
    font-size: 11px;
}
QLabel#settingTitle {
    font-size: 13px;
    font-weight: 600;
}
QLabel#settingDescription {
    color: #8F7FA1;
    font-size: 11px;
}
QLabel#speechPreview {
    color: #D7C9E4;
    font-size: 12px;
}
QLabel#phaseBadge {
    font-size: 11px;
    font-weight: 700;
    padding: 4px 11px;
    border-radius: 11px;
}
QLabel#settingValue {
    color: #FFD1DF;
    font-size: 12px;
    font-weight: 600;
}

QFrame[variant="card"] {
    background-color: rgba(255, 255, 255, 0.046);
    border: 1px solid rgba(255, 255, 255, 0.075);
    border-radius: 20px;
}
QFrame[variant="innerCard"] {
    background-color: rgba(255, 255, 255, 0.038);
    border: 1px solid rgba(255, 255, 255, 0.055);
    border-radius: 17px;
}
QFrame[variant="statCard"] {
    background-color: rgba(255, 255, 255, 0.045);
    border: 1px solid rgba(255, 255, 255, 0.065);
    border-radius: 17px;
}
QFrame[variant="navBar"] {
    background-color: rgba(255, 255, 255, 0.04);
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 18px;
}

QPushButton {
    color: #F8F2FC;
    background-color: rgba(255, 255, 255, 0.075);
    border: 1px solid rgba(255, 255, 255, 0.065);
    border-radius: 15px;
    padding: 9px 15px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: rgba(255, 255, 255, 0.12);
    border-color: rgba(255, 255, 255, 0.12);
}
QPushButton:pressed {
    background-color: rgba(255, 255, 255, 0.16);
}
QPushButton:disabled {
    color: rgba(255, 255, 255, 0.28);
    background-color: rgba(255, 255, 255, 0.03);
    border-color: rgba(255, 255, 255, 0.03);
}
QPushButton[variant="primary"] {
    color: #2C1725;
    border: 1px solid rgba(255, 255, 255, 0.18);
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #FFA6C1, stop: 0.55 #F8A4DB, stop: 1 #C3A2FF
    );
    padding: 11px 20px;
    font-weight: 700;
    border-radius: 17px;
}
QPushButton[variant="primary"]:hover {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #FFB7CE, stop: 0.55 #FFB4E5, stop: 1 #D1B7FF
    );
}
QPushButton[variant="primary"]:pressed {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #E995B0, stop: 0.55 #E492C7, stop: 1 #AE8FEB
    );
}
QPushButton[variant="primary"]:disabled {
    color: rgba(44, 23, 37, 0.45);
    background-color: rgba(255, 255, 255, 0.08);
    border-color: transparent;
}
QPushButton[variant="ghost"] {
    color: #B1A2C1;
    background-color: transparent;
    border-color: transparent;
}
QPushButton[variant="ghost"]:hover {
    color: #F8F2FC;
    background-color: rgba(255, 255, 255, 0.07);
}
QPushButton[variant="nav"] {
    color: #A89AB8;
    background-color: transparent;
    border-color: transparent;
    border-radius: 13px;
    padding: 8px 4px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton[variant="nav"]:hover {
    color: #F8F2FC;
    background-color: rgba(255, 255, 255, 0.06);
}
QPushButton[variant="nav"]:checked {
    color: #2C1725;
    border-color: rgba(255, 255, 255, 0.2);
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #FFB0C8, stop: 0.62 #F8A9DD, stop: 1 #C7A9FF
    );
}
QPushButton[variant="chip"] {
    color: #C5B6D6;
    background-color: rgba(255, 255, 255, 0.055);
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 11px;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton[variant="chip"]:hover {
    color: #F8F2FC;
    background-color: rgba(255, 255, 255, 0.1);
}
QPushButton[variant="chip"]:checked {
    color: #2C1725;
    background-color: #FFD0DD;
    border-color: transparent;
}
QPushButton[variant="icon"] {
    color: #C3B4D5;
    background-color: rgba(255, 255, 255, 0.05);
    border-color: rgba(255, 255, 255, 0.055);
    border-radius: 15px;
    padding: 0px;
    font-size: 17px;
    font-weight: 500;
}
QPushButton[variant="icon"]:hover {
    color: #2C1725;
    background-color: #FFAFC7;
    border-color: transparent;
}
QPushButton[variant="danger"] {
    color: #FFB6C0;
    background-color: rgba(255, 127, 145, 0.09);
    border-color: rgba(255, 127, 145, 0.14);
}
QPushButton[variant="danger"]:hover {
    color: #FFF5F7;
    background-color: rgba(255, 127, 145, 0.2);
}

QSpinBox {
    color: #F8F2FC;
    background-color: rgba(255, 255, 255, 0.065);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    padding: 5px 8px;
    min-width: 44px;
    font-weight: 600;
    selection-background-color: #FF9DBA;
    selection-color: #2C1725;
}
QSpinBox:focus {
    border-color: rgba(255, 143, 177, 0.7);
}
QSpinBox:disabled {
    color: rgba(255, 255, 255, 0.32);
    background-color: rgba(255, 255, 255, 0.025);
}

QSlider::groove:horizontal {
    height: 5px;
    border-radius: 2px;
    background-color: rgba(255, 255, 255, 0.12);
}
QSlider::sub-page:horizontal {
    border-radius: 2px;
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #FF9FBD, stop: 1 #B796FF
    );
}
QSlider::handle:horizontal {
    width: 18px;
    height: 18px;
    margin: -7px 0;
    border-radius: 9px;
    background-color: #FFF8FC;
    border: 3px solid #FF9FBE;
}
QSlider::handle:horizontal:hover {
    border-color: #FFD0DF;
}
QSlider::handle:horizontal:disabled {
    background-color: rgba(255, 255, 255, 0.35);
    border-color: rgba(255, 255, 255, 0.2);
}

QScrollArea {
    border: none;
    background: transparent;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    width: 6px;
    margin: 2px 0px;
    background: transparent;
}
QScrollBar::handle:vertical {
    min-height: 28px;
    border-radius: 3px;
    background-color: rgba(255, 255, 255, 0.18);
}
QScrollBar::handle:vertical:hover {
    background-color: rgba(255, 255, 255, 0.32);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
    background: transparent;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}

QListWidget {
    color: #C9BBD9;
    background: transparent;
    border: none;
    outline: none;
    font-size: 12px;
}
QListWidget::item {
    background-color: rgba(255, 255, 255, 0.038);
    border: 1px solid rgba(255, 255, 255, 0.04);
    border-radius: 10px;
    padding: 6px 10px;
    margin-bottom: 4px;
}
QListWidget::item:selected {
    color: #F8F2FC;
    background-color: rgba(255, 143, 177, 0.14);
}

QMenu {
    color: #F8F2FC;
    background-color: #241A30;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 13px;
    padding: 8px;
}
QMenu::item {
    padding: 8px 28px 8px 14px;
    border-radius: 8px;
    background: transparent;
}
QMenu::item:selected {
    background-color: rgba(255, 143, 177, 0.18);
}
QMenu::item:disabled {
    color: #8F7FA1;
}
QMenu::indicator {
    width: 12px;
    height: 12px;
    margin-left: 6px;
}
QMenu::indicator:unchecked {
    border: 1px solid rgba(255, 255, 255, 0.28);
    border-radius: 6px;
    background-color: transparent;
}
QMenu::indicator:checked {
    background-color: #FF9FBE;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 6px;
}
QMenu::separator {
    height: 1px;
    background-color: rgba(255, 255, 255, 0.08);
    margin: 6px 8px;
}
QToolTip {
    color: #F8F2FC;
    background-color: #2A1F37;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 7px;
    padding: 5px 8px;
}
QMessageBox {
    background-color: #241A30;
}
QMessageBox QLabel {
    color: #F8F2FC;
}
QMessageBox QPushButton {
    min-width: 76px;
}
"""


def apply_theme(app: QApplication) -> None:
    """Apply the shared font and stylesheet."""

    app.setStyle("Fusion")
    app.setFont(make_font(13))
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG_BOTTOM))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#1B1426"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#241A30"))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor("#2A1F37"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#2C1725"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#2A1F37"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    app.setPalette(palette)
    app.setStyleSheet(APP_STYLESHEET)
