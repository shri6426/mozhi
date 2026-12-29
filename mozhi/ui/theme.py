"""MOZHI design system: themes, accents, typefaces, and the stylesheet.

Two rules hold it together. The accent means "live": recording, the one primary
action, and the current selection, nothing else. And your words are set in a
reading face (Sitka) while the interface around them stays in Segoe UI.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette


_UI_DIR = Path(__file__).resolve().parent
_CHECK_SVG = (_UI_DIR / "check.svg").as_posix()
_CHECK_DARK_SVG = (_UI_DIR / "check_dark.svg").as_posix()
_CHEVRON_LIGHT_SVG = (_UI_DIR / "chevron_light.svg").as_posix()
_CHEVRON_DARK_SVG = (_UI_DIR / "chevron_dark.svg").as_posix()
APP_ICON_PATH = (_UI_DIR / "mozhi.ico").as_posix()


def _relative_luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    channels = [int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@dataclass(frozen=True)
class ThemePalette:
    id: str
    name: str
    description: str
    is_dark: bool
    bg: str
    rail: str
    surface: str
    surface_alt: str
    surface_hover: str
    input_bg: str
    border: str
    border_strong: str
    ink: str
    ink_soft: str
    muted: str
    danger: str
    danger_soft: str
    success: str
    success_soft: str
    warn: str


@dataclass(frozen=True)
class AccentSpec:
    id: str
    name: str
    hex: str
    hover: str
    soft_dark: str
    soft_light: str
    border_dark: str
    border_light: str
    text_dark: str
    text_light: str


THEMES: dict[str, ThemePalette] = {
    "obsidian": ThemePalette(
        id="obsidian",
        name="Ink",
        description="Deep indigo, easy on the eyes",
        is_dark=True,
        bg="#1a1d2c",
        rail="#141724",
        surface="#222638",
        surface_alt="#2b3046",
        surface_hover="#343a53",
        input_bg="#151827",
        border="#2e344b",
        border_strong="#474e6c",
        ink="#eef0f8",
        ink_soft="#c9cde0",
        muted="#979db9",
        danger="#ff7a8f",
        danger_soft="#40202e",
        success="#5fd39a",
        success_soft="#1b3a33",
        warn="#f3b557",
    ),
    "parchment": ThemePalette(
        id="parchment",
        name="Paper",
        description="Clean white paper",
        is_dark=False,
        bg="#fafbfd",
        rail="#f0f2f8",
        surface="#ffffff",
        surface_alt="#e0e4f0",
        surface_hover="#d3d9e9",
        input_bg="#ffffff",
        border="#dde1ec",
        border_strong="#b4bbcf",
        ink="#1b1e2e",
        ink_soft="#3c4159",
        muted="#5f6580",
        danger="#c4213f",
        danger_soft="#fbe6ea",
        success="#167a4b",
        success_soft="#dff3e8",
        warn="#9a5a00",
    ),
    "midnight": ThemePalette(
        id="midnight",
        name="Midnight",
        description="True black for OLED screens",
        is_dark=True,
        bg="#000000",
        rail="#000000",
        surface="#0f1016",
        surface_alt="#191b24",
        surface_hover="#242733",
        input_bg="#0a0b10",
        border="#22242f",
        border_strong="#3e4152",
        ink="#f1f2f8",
        ink_soft="#c6c8d6",
        muted="#8f93a8",
        danger="#ff7a8f",
        danger_soft="#351620",
        success="#5fd39a",
        success_soft="#0f2a21",
        warn="#f3b557",
    ),
    "graphite": ThemePalette(
        id="graphite",
        name="Graphite",
        description="Neutral grey",
        is_dark=True,
        bg="#26282d",
        rail="#1f2125",
        surface="#2f3238",
        surface_alt="#383b43",
        surface_hover="#42464f",
        input_bg="#212327",
        border="#3a3e46",
        border_strong="#575c68",
        ink="#f2f3f5",
        ink_soft="#cdd0d8",
        muted="#a0a5b1",
        danger="#ff7a8f",
        danger_soft="#45252d",
        success="#5fd39a",
        success_soft="#213f33",
        warn="#f3b557",
    ),
}

ACCENTS: dict[str, AccentSpec] = {
    "ember": AccentSpec(
        "ember", "Ember", "#ff5c35", "#ff7754",
        "#2e1813", "#ffece6", "#6b2e21", "#f6b7a4", "#ffb09c", "#b83214",
    ),
    "mint": AccentSpec(
        "mint", "Mint", "#10b981", "#34d399",
        "#0e2920", "#e6f9f1", "#1d5f49", "#9be2c7", "#6ee7b7", "#0a714f",
    ),
    "amber": AccentSpec(
        "amber", "Amber", "#f59e0b", "#fbbf24",
        "#2d210b", "#fef5e1", "#6c4d14", "#f5d38c", "#fcd34d", "#9a5d04",
    ),
    "cobalt": AccentSpec(
        "cobalt", "Cobalt", "#3b82f6", "#60a5fa",
        "#111e33", "#e8f1fe", "#23457d", "#a5c8fb", "#93c5fd", "#1d4ed8",
    ),
    "violet": AccentSpec(
        "violet", "Violet", "#a855f7", "#c084fc",
        "#221433", "#f4ecfe", "#4f2b78", "#d7b4fb", "#d8b4fe", "#7e22ce",
    ),
    "rose": AccentSpec(
        "rose", "Rose", "#f43f5e", "#fb7185",
        "#2f121b", "#ffe9ee", "#70243a", "#f8afc0", "#fda4af", "#be123c",
    ),
}

DEFAULT_THEME_ID = "obsidian"
DEFAULT_ACCENT_ID = "ember"

# Active module-level defaults (updated by set_active_theme for legacy callers)
FONT_FAMILY = "Segoe UI"
# Windows 11 ships the Variable cuts; Windows 10 falls back to classic Segoe UI.
UI_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter"]
WORDS_FAMILIES = ["Sitka Text", "Georgia", "Bitstream Charter", "serif"]
MONO_FAMILY = "Cascadia Code, Consolas, monospace"
FONT_SIZE = 14


def ui_font(px: int, weight: QFont.Weight = QFont.Normal) -> QFont:
    f = QFont(UI_FAMILIES)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def words_font(px: int) -> QFont:
    """The reading face, used only for what the user said."""
    f = QFont(WORDS_FAMILIES)
    f.setPixelSize(px)
    return f

BG = THEMES[DEFAULT_THEME_ID].bg
SURFACE = THEMES[DEFAULT_THEME_ID].surface
SURFACE_ALT = THEMES[DEFAULT_THEME_ID].surface_alt
SURFACE_HOVER = THEMES[DEFAULT_THEME_ID].surface_hover
BORDER = THEMES[DEFAULT_THEME_ID].border
INK = THEMES[DEFAULT_THEME_ID].ink
INK_SOFT = THEMES[DEFAULT_THEME_ID].ink_soft
MUTED = THEMES[DEFAULT_THEME_ID].muted
ACCENT = ACCENTS[DEFAULT_ACCENT_ID].hex
DANGER = THEMES[DEFAULT_THEME_ID].danger
SUCCESS = THEMES[DEFAULT_THEME_ID].success
WARN = THEMES[DEFAULT_THEME_ID].warn


@dataclass(frozen=True)
class ActiveTheme:
    palette: ThemePalette
    accent: AccentSpec

    @property
    def accent_soft(self) -> str:
        return self.accent.soft_dark if self.palette.is_dark else self.accent.soft_light

    @property
    def accent_border(self) -> str:
        return self.accent.border_dark if self.palette.is_dark else self.accent.border_light

    @property
    def accent_text(self) -> str:
        return self.accent.text_dark if self.palette.is_dark else self.accent.text_light

    @property
    def on_accent(self) -> str:
        # Pick whichever of near-black / white has more contrast on the accent fill.
        # (threshold from the WCAG contrast crossover at L ~= 0.179).
        return "#14110b" if _relative_luminance(self.accent.hex) > 0.179 else "#ffffff"


SYSTEM_THEME_ID = "system"


def system_theme_id() -> str:
    """Light or dark theme id matching the Windows setting."""
    app = QGuiApplication.instance()
    try:
        light = app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Light
    except AttributeError:  # Qt older than 6.5
        light = False
    return "parchment" if light else "obsidian"


def resolve_theme(theme_id: str | None = None, accent_id: str | None = None) -> ActiveTheme:
    if theme_id == SYSTEM_THEME_ID:
        theme_id = system_theme_id()
    t = THEMES.get((theme_id or DEFAULT_THEME_ID).strip().lower(), THEMES[DEFAULT_THEME_ID])
    a = ACCENTS.get((accent_id or DEFAULT_ACCENT_ID).strip().lower(), ACCENTS[DEFAULT_ACCENT_ID])
    return ActiveTheme(t, a)


def apply_palette(app, theme_id: str | None = None, accent_id: str | None = None) -> ActiveTheme:
    active = resolve_theme(theme_id, accent_id)
    t, a = active.palette, active.accent
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(t.bg))
    pal.setColor(QPalette.WindowText, QColor(t.ink))
    pal.setColor(QPalette.Base, QColor(t.input_bg))
    pal.setColor(QPalette.AlternateBase, QColor(t.surface_alt))
    pal.setColor(QPalette.Text, QColor(t.ink))
    pal.setColor(QPalette.Button, QColor(t.surface_alt))
    pal.setColor(QPalette.ButtonText, QColor(t.ink))
    pal.setColor(QPalette.Highlight, QColor(a.hex))
    pal.setColor(QPalette.HighlightedText, QColor(active.on_accent))
    pal.setColor(QPalette.ToolTipBase, QColor(t.surface_alt))
    pal.setColor(QPalette.ToolTipText, QColor(t.ink))
    pal.setColor(QPalette.PlaceholderText, QColor(t.muted))
    app.setPalette(pal)
    return active


def apply_dark_palette(app) -> None:
    apply_palette(app, DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)


def build_stylesheet(theme_id: str | None = None, accent_id: str | None = None) -> str:
    active = resolve_theme(theme_id, accent_id)
    t, a = active.palette, active.accent
    a_soft, a_text, on_a = active.accent_soft, active.accent_text, active.on_accent
    chevron = _CHEVRON_LIGHT_SVG if t.is_dark else _CHEVRON_DARK_SVG
    check = _CHECK_DARK_SVG if on_a != "#ffffff" else _CHECK_SVG
    ui = ", ".join(f"'{f}'" for f in UI_FAMILIES)
    words = ", ".join(f"'{f}'" for f in WORDS_FAMILIES)

    return f"""
QWidget {{ background: transparent; color: {t.ink}; font-family: {ui}; font-size: {FONT_SIZE}px; }}
QMainWindow, QDialog, QMessageBox, QFrame#Canvas {{ background: {t.bg}; }}
QFrame#Rail {{ background: {t.rail}; border: none; }}
QFrame#Divider {{ background: {t.border}; border: none; max-height: 1px; min-height: 1px; }}
QFrame#VDivider {{ background: {t.border}; border: none; max-width: 1px; min-width: 1px; }}

QLabel {{ background: transparent; }}
QLabel#Wordmark {{ font-size: 16px; font-weight: 700; }}
QLabel#Hero {{ font-size: 30px; font-weight: 600; }}
QLabel#DisplayTitle {{ font-size: 28px; font-weight: 600; }}
QLabel#SectionTitle {{ font-size: 17px; font-weight: 600; }}
QLabel#RowTitle {{ font-size: 14px; font-weight: 500; }}
QLabel#PageSubtitle {{ font-size: 14px; color: {t.muted}; }}
QLabel#Muted {{ font-size: 13px; color: {t.muted}; }}
QLabel#EmptyState {{ font-size: 14px; color: {t.muted}; }}
QLabel#Timer {{ font-size: 20px; font-weight: 600; color: {t.ink}; }}
QLabel#Active {{ font-size: 13px; font-weight: 600; color: {a_text}; }}
QLabel#Words {{ font-family: {words}; font-size: 18px; }}
QLabel#Keycap {{
    background: {t.surface}; border: 1px solid {t.border_strong}; border-bottom-width: 2px;
    border-radius: 5px; padding: 2px 8px; font-size: 13px; font-weight: 500;
}}

QPushButton {{
    background: {t.surface_alt}; border: 1px solid transparent; color: {t.ink};
    padding: 7px 15px; border-radius: 6px; font-weight: 500;
}}
QPushButton:hover {{ background: {t.surface_hover}; }}
QPushButton:focus {{ border-color: {t.ink_soft}; }}
QPushButton:disabled {{ color: {t.muted}; background: {t.surface}; }}
QPushButton#Primary {{ background: {a.hex}; color: {on_a}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {a.hover}; }}
QPushButton#Primary:disabled {{ background: {t.surface_alt}; color: {t.muted}; }}
QPushButton#Ghost {{ background: transparent; color: {t.ink_soft}; padding: 7px 10px; }}
QPushButton#Ghost:hover {{ background: {t.surface_alt}; color: {t.ink}; }}
QPushButton#Ghost:disabled {{ color: {t.border_strong}; }}
QPushButton#Danger {{ background: transparent; color: {t.danger}; padding: 7px 10px; }}
QPushButton#Danger:hover {{ background: {t.danger_soft}; }}
QPushButton#Danger:disabled {{ color: {t.border_strong}; }}
QPushButton#NavBtn {{
    background: transparent; color: {t.ink_soft}; text-align: left;
    padding: 9px 12px; icon-size: 18px;
}}
QPushButton#NavBtn:hover {{ background: {t.surface_alt}; color: {t.ink}; }}
QPushButton#NavBtn:checked {{ background: {t.surface_alt}; color: {t.ink}; font-weight: 600; }}
QPushButton#Choice {{ background: transparent; color: {t.muted}; padding: 6px 12px; }}
QPushButton#Choice:hover {{ color: {t.ink}; }}
QPushButton#Choice:checked {{ background: {t.surface_alt}; color: {t.ink}; font-weight: 600; }}
QPushButton#Choice:focus, QPushButton#NavBtn:focus, QPushButton#Ghost:focus {{ border-color: {t.ink_soft}; }}
QPushButton#PresetChip {{ background: transparent; border: 1px solid {t.border_strong}; padding: 8px 14px; }}
QPushButton#PresetChip:hover {{ background: {t.surface_alt}; }}
QPushButton#PresetChip:checked {{ background: {a_soft}; border: 1px solid {a.hex}; color: {a_text}; font-weight: 600; }}

QLineEdit, QTextEdit, QComboBox {{
    background: {t.input_bg}; border: 1px solid {t.border_strong}; color: {t.ink};
    padding: 7px 11px; border-radius: 6px;
    selection-background-color: {a.hex}; selection-color: {on_a};
}}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{ border-color: {a.hex}; }}
QTextEdit#Transcript, QTextEdit#Transcript:focus {{
    background: transparent; border: none; padding: 0; font-family: {words}; font-size: 21px;
}}
QTextEdit#Reader, QTextEdit#Reader:focus {{
    background: transparent; border: none; padding: 0; font-family: {words}; font-size: 18px;
}}
QComboBox {{ padding-right: 28px; min-height: 20px; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({chevron}); width: 11px; height: 11px; }}
QComboBox QAbstractItemView {{
    background: {t.surface}; border: 1px solid {t.border_strong}; color: {t.ink};
    selection-background-color: {t.surface_alt}; selection-color: {t.ink}; outline: none; padding: 4px;
}}
QCheckBox::indicator {{ width: 17px; height: 17px; background: {t.input_bg}; border: 1px solid {t.border_strong}; border-radius: 4px; }}
QCheckBox::indicator:checked {{ background: {a.hex}; border-color: {a.hex}; image: url({check}); }}
QSlider::groove:horizontal {{ background: {t.border_strong}; height: 4px; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {a.hex}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {t.ink}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QProgressBar {{ background: {t.surface_alt}; border: none; border-radius: 3px; min-height: 6px; max-height: 6px; color: transparent; }}
QProgressBar::chunk {{ background: {a.hex}; border-radius: 3px; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.border_strong}; border-radius: 3px; min-height: 32px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t.border_strong}; border-radius: 3px; min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QListWidget {{ background: transparent; border: none; outline: none; }}
QTableWidget {{
    background: transparent; border: none; border-top: 1px solid {t.border};
    selection-background-color: {t.surface_alt}; selection-color: {t.ink}; outline: none;
}}
QTableWidget::item {{ padding: 6px 4px; border-bottom: 1px solid {t.border}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; color: {t.muted}; border: none; padding: 8px 4px; font-size: 13px; font-weight: 500; }}

QMenu {{ background: {t.surface}; border: 1px solid {t.border_strong}; border-radius: 8px; padding: 5px; color: {t.ink}; }}
QMenu::item {{ padding: 7px 20px; border-radius: 5px; }}
QMenu::item:selected {{ background: {t.surface_alt}; }}
QMenu::item:disabled {{ color: {t.muted}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 5px 8px; }}
QToolTip {{ background: {t.surface}; color: {t.ink}; border: 1px solid {t.border_strong}; padding: 5px 8px; }}
"""


STYLESHEET = build_stylesheet(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)

__all__ = [
    "ThemePalette", "AccentSpec", "ActiveTheme",
    "THEMES", "ACCENTS", "DEFAULT_THEME_ID", "DEFAULT_ACCENT_ID",
    "SYSTEM_THEME_ID", "system_theme_id", "ui_font", "words_font",
    "resolve_theme", "apply_palette", "apply_dark_palette", "build_stylesheet",
    "STYLESHEET", "BG", "SURFACE", "SURFACE_ALT", "SURFACE_HOVER",
    "BORDER", "INK", "INK_SOFT", "MUTED", "ACCENT", "DANGER", "SUCCESS", "WARN",
    "FONT_FAMILY", "MONO_FAMILY", "FONT_SIZE",
]
