"""MOZHI bespoke design system — handcrafted themes, accents, and live QSS generator.

Moves away from generic dark-blue SaaS styling toward a calm, tactile,
hardware-inspired aesthetic (matte obsidian, warm parchment light mode,
deep OLED midnight, studio graphite) with live-switchable signal accents.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QColor, QPalette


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
        name="Obsidian",
        description="Matte charcoal studio",
        is_dark=True,
        bg="#101012",
        rail="#0b0b0d",
        surface="#17171a",
        surface_alt="#1f1f24",
        surface_hover="#28282f",
        input_bg="#0d0d10",
        border="#27272e",
        border_strong="#3a3a44",
        ink="#f4f3ef",
        ink_soft="#cac9c4",
        muted="#85858e",
        danger="#f43f5e",
        danger_soft="#36141d",
        success="#22c55e",
        success_soft="#10291b",
        warn="#f59e0b",
    ),
    "parchment": ThemePalette(
        id="parchment",
        name="Parchment",
        description="Warm editorial paper",
        is_dark=False,
        bg="#f3f1eb",
        rail="#e9e6de",
        surface="#faf9f5",
        surface_alt="#efede6",
        surface_hover="#e5e2d9",
        input_bg="#ffffff",
        border="#d8d4c8",
        border_strong="#bfb9ab",
        ink="#181715",
        ink_soft="#3f3d38",
        muted="#726e65",
        danger="#dc2626",
        danger_soft="#fee2e2",
        success="#15803d",
        success_soft="#dcfce7",
        warn="#b45309",
    ),
    "midnight": ThemePalette(
        id="midnight",
        name="Midnight",
        description="Pure deep ink OLED",
        is_dark=True,
        bg="#08080b",
        rail="#040406",
        surface="#101016",
        surface_alt="#171721",
        surface_hover="#212130",
        input_bg="#060609",
        border="#222230",
        border_strong="#333349",
        ink="#f3f3f7",
        ink_soft="#c4c5d2",
        muted="#7f8196",
        danger="#fb7185",
        danger_soft="#34121b",
        success="#34d399",
        success_soft="#0c2a21",
        warn="#fbbf24",
    ),
    "graphite": ThemePalette(
        id="graphite",
        name="Graphite",
        description="Soft neutral studio",
        is_dark=True,
        bg="#1a1b1f",
        rail="#141519",
        surface="#222429",
        surface_alt="#2b2d34",
        surface_hover="#343740",
        input_bg="#16171b",
        border="#34363f",
        border_strong="#474a56",
        ink="#f2f3f5",
        ink_soft="#c9ccd4",
        muted="#8e929e",
        danger="#f43f5e",
        danger_soft="#391721",
        success="#22c55e",
        success_soft="#122d1f",
        warn="#f59e0b",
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
MONO_FAMILY = "Cascadia Code, Consolas, monospace"
FONT_SIZE = 13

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


def resolve_theme(theme_id: str | None = None, accent_id: str | None = None) -> ActiveTheme:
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
    a_soft = active.accent_soft
    a_border = active.accent_border
    a_text = active.accent_text
    on_a = active.on_accent
    check_svg = _CHECK_DARK_SVG if on_a != "#ffffff" else _CHECK_SVG
    chevron_svg = _CHEVRON_LIGHT_SVG if t.is_dark else _CHEVRON_DARK_SVG

    return f"""
QWidget {{
    background: transparent;
    color: {t.ink};
    font-family: '{FONT_FAMILY}';
    font-size: {FONT_SIZE}px;
}}
QMainWindow, QDialog {{
    background: {t.bg};
}}
QFrame#Canvas {{
    background: {t.bg};
}}
QFrame#Rail {{
    background: {t.rail};
    border-right: 1px solid {t.border};
}}
QFrame#Divider {{
    background: {t.border};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}
QFrame#VDivider {{
    background: {t.border};
    border: none;
    max-width: 1px;
    min-width: 1px;
}}
QFrame#Panel {{
    background: {t.surface};
    border: 1px solid {t.border};
    border-radius: 14px;
}}
QFrame#SubPanel {{
    background: {t.surface_alt};
    border: 1px solid {t.border};
    border-radius: 10px;
}}
QFrame#TranscriptPane {{
    background: {t.surface};
    border: 1px solid {t.border};
    border-radius: 14px;
}}
QLabel {{
    color: {t.ink};
    background: transparent;
}}
QLabel#DisplayTitle {{
    font-size: 26px;
    font-weight: 700;
    color: {t.ink};
}}
QLabel#PageTitle {{
    font-size: 22px;
    font-weight: 700;
    color: {t.ink};
}}
QLabel#PageSubtitle {{
    font-size: 13px;
    color: {t.muted};
}}
QLabel#SectionTitle {{
    font-size: 13px;
    font-weight: 700;
    color: {t.ink};
}}
QLabel#Eyebrow {{
    font-family: {MONO_FAMILY};
    font-size: 10px;
    font-weight: 600;
    color: {t.muted};
}}
QLabel#MonoMeta {{
    font-family: {MONO_FAMILY};
    font-size: 11px;
    color: {t.muted};
}}
QLabel#EmptyState {{
    color: {t.muted};
    font-size: 13px;
    background: transparent;
}}
QLabel#Muted {{
    color: {t.muted};
    font-size: 12px;
}}
QLabel#Keycap {{
    background: {t.surface_alt};
    border: 1px solid {t.border_strong};
    border-bottom: 2px solid {t.border_strong};
    border-radius: 6px;
    padding: 3px 9px;
    color: {t.ink};
    font-family: {MONO_FAMILY};
    font-size: 11px;
    font-weight: 600;
}}
QLabel#Pill {{
    background: {a_soft};
    border: 1px solid {a_border};
    border-radius: 10px;
    padding: 2px 10px;
    color: {a_text};
    font-family: {MONO_FAMILY};
    font-size: 10px;
    font-weight: 600;
}}
QLabel#PillNeutral {{
    background: {t.surface_alt};
    border: 1px solid {t.border};
    border-radius: 10px;
    padding: 2px 10px;
    color: {t.muted};
    font-family: {MONO_FAMILY};
    font-size: 10px;
    font-weight: 600;
}}
QLabel#PillOk {{
    background: {t.success_soft};
    border: 1px solid {t.success};
    border-radius: 10px;
    padding: 2px 10px;
    color: {t.success};
    font-family: {MONO_FAMILY};
    font-size: 10px;
    font-weight: 600;
}}
QPushButton {{
    background: {t.surface_alt};
    border: 1px solid {t.border_strong};
    color: {t.ink};
    padding: 7px 14px;
    border-radius: 9px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: {t.surface_hover};
    border-color: {a.hex};
}}
QPushButton:pressed {{
    background: {a_soft};
}}
QPushButton:disabled {{
    color: {t.muted};
    background: {t.surface};
    border-color: {t.border};
}}
QPushButton#Primary {{
    background: {a.hex};
    border: 1px solid {a.hex};
    color: {on_a};
    font-weight: 600;
    padding: 8px 18px;
    border-radius: 9px;
}}
QPushButton#Primary:hover {{
    background: {a.hover};
    border-color: {a.hover};
}}
QPushButton#Danger:disabled, QPushButton#TableBtnDanger:disabled,
QPushButton#Primary:disabled, QPushButton#TableBtnPrimary:disabled,
QPushButton#Recording:disabled {{
    background: {t.surface};
    border: 1px solid {t.border};
    color: {t.muted};
}}
QPushButton#Ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {t.ink_soft};
    padding: 5px 10px;
    border-radius: 7px;
    font-weight: 500;
}}
QPushButton#Ghost:hover {{
    background: {t.surface_hover};
    color: {t.ink};
}}
QPushButton#Recording {{
    background: {t.danger};
    border: 1px solid {t.danger};
    color: #ffffff;
    font-weight: 600;
    padding: 8px 18px;
    border-radius: 9px;
}}
QPushButton#Danger {{
    background: {t.danger_soft};
    border: 1px solid {t.danger};
    color: {t.danger};
    font-weight: 600;
}}
QPushButton#Danger:hover {{
    background: {t.danger};
    color: #ffffff;
}}
QPushButton#NavBtn {{
    background: transparent;
    border: 1px solid transparent;
    color: {t.muted};
    text-align: left;
    padding: 9px 12px;
    border-radius: 9px;
    font-size: 13px;
    font-weight: 500;
    icon-size: 18px;
}}
QPushButton#NavBtn:hover {{
    background: {t.surface};
    color: {t.ink};
}}
QPushButton#NavBtn:checked {{
    background: {t.surface_alt};
    border: 1px solid {t.border_strong};
    color: {t.ink};
    font-weight: 600;
}}
QPushButton#ToneTab {{
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    color: {t.muted};
    padding: 7px 14px;
    border-radius: 0px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton#ToneTab:hover {{
    color: {t.ink};
}}
QPushButton#ToneTab:checked {{
    color: {t.ink};
    border-bottom: 2px solid {a.hex};
}}
QPushButton#SegBtn {{
    background: transparent;
    border: 1px solid transparent;
    color: {t.muted};
    padding: 6px 14px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#SegBtn:hover {{
    color: {t.ink};
}}
QPushButton#SegBtn:disabled {{
    color: {t.muted};
    background: {t.surface};
}}
QPushButton#SegBtn:checked {{
    background: {t.surface_alt};
    border: 1px solid {t.border_strong};
    color: {t.ink};
}}
QPushButton#PresetChip {{
    background: {t.surface_alt};
    border: 1px solid {t.border};
    color: {t.ink_soft};
    padding: 8px 14px;
    border-radius: 10px;
    font-family: {MONO_FAMILY};
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#PresetChip:hover {{
    border-color: {t.border_strong};
    color: {t.ink};
}}
QPushButton#PresetChip:checked {{
    background: {a_soft};
    border: 1.5px solid {a.hex};
    color: {a_text};
}}
QPushButton#TableBtn {{
    background: {t.surface_alt};
    border: 1px solid {t.border_strong};
    color: {t.ink};
    padding: 3px 12px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#TableBtn:hover {{
    background: {t.surface_hover};
    border-color: {a.hex};
}}
QPushButton#TableBtn:disabled {{
    background: {t.surface};
    border-color: {t.border};
    color: {t.muted};
}}
QPushButton#TableBtnPrimary {{
    background: {a.hex};
    border: 1px solid {a.hex};
    color: {on_a};
    padding: 3px 12px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#TableBtnPrimary:hover {{
    background: {a.hover};
}}
QPushButton#TableBtnDanger {{
    background: {t.danger_soft};
    border: 1px solid {t.danger};
    color: {t.danger};
    padding: 3px 12px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#TableBtnDanger:hover {{
    background: {t.danger};
    color: #ffffff;
}}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {t.input_bg};
    border: 1px solid {t.border};
    color: {t.ink};
    padding: 7px 11px;
    border-radius: 9px;
    selection-background-color: {a.hex};
    selection-color: {on_a};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {a.hex};
}}
QTextEdit#EditorialText {{
    background: transparent;
    border: none;
    padding: 4px 0px;
    font-size: 14px;
    color: {t.ink};
}}
QTextEdit#EditorialTextRaw {{
    background: transparent;
    border: none;
    padding: 4px 0px;
    font-size: 14px;
    color: {t.ink_soft};
}}
QComboBox {{
    padding-right: 28px;
}}
QComboBox::drop-down {{
    border: none;
    width: 26px;
    subcontrol-origin: padding;
    subcontrol-position: center right;
}}
QComboBox::down-arrow {{
    image: url({chevron_svg});
    width: 11px;
    height: 11px;
}}
QComboBox QAbstractItemView {{
    background: {t.surface_alt};
    border: 1px solid {t.border_strong};
    color: {t.ink};
    selection-background-color: {a.hex};
    selection-color: {on_a};
    outline: none;
    padding: 4px;
}}
QCheckBox {{
    color: {t.ink_soft};
    spacing: 9px;
    padding: 2px 0;
}}
QCheckBox:hover {{
    color: {t.ink};
}}
QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    background: {t.input_bg};
    border: 1px solid {t.border_strong};
    border-radius: 5px;
}}
QCheckBox::indicator:hover {{
    border-color: {a.hex};
}}
QCheckBox::indicator:checked {{
    background: {a.hex};
    border-color: {a.hex};
    image: url({check_svg});
}}
QSlider::groove:horizontal {{
    background: {t.border};
    height: 4px;
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {a.hex};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {t.ink};
    border: 2px solid {a.hex};
    width: 14px;
    height: 14px;
    margin: -6px 0;
    border-radius: 8px;
}}
QProgressBar {{
    background: {t.input_bg};
    border: 1px solid {t.border};
    border-radius: 4px;
    height: 6px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: {a.hex};
    border-radius: 3px;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 7px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {t.border_strong};
    border-radius: 3px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {a.hex};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 7px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {t.border_strong};
    border-radius: 3px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {a.hex};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}
QTableWidget {{
    background: {t.surface};
    alternate-background-color: {t.rail};
    border: 1px solid {t.border};
    border-radius: 12px;
    gridline-color: {t.border};
    color: {t.ink};
    selection-background-color: {a_soft};
    selection-color: {t.ink};
    outline: none;
}}
QTableCornerButton::section {{
    background: {t.surface_alt};
    border: none;
    border-bottom: 1px solid {t.border};
}}
QTableWidget::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {t.border};
}}
QTableWidget::item:selected {{
    background: {a_soft};
    color: {t.ink};
}}
QTableWidget::item:hover {{
    background: {t.surface_hover};
}}
QHeaderView::section {{
    background: {t.surface_alt};
    color: {t.muted};
    border: none;
    border-bottom: 1px solid {t.border};
    padding: 8px 10px;
    font-family: {MONO_FAMILY};
    font-size: 11px;
    font-weight: 600;
}}
QHeaderView::section:first {{
    border-top-left-radius: 11px;
}}
QHeaderView::section:last {{
    border-top-right-radius: 11px;
}}
QHeaderView::section:only-one {{
    border-top-left-radius: 11px;
    border-top-right-radius: 11px;
}}
QMenu {{
    background: {t.surface_alt};
    border: 1px solid {t.border_strong};
    border-radius: 9px;
    padding: 4px;
    color: {t.ink};
}}
QMenu::item {{
    padding: 6px 18px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background: {a.hex};
    color: {on_a};
}}
QMenu::item:disabled {{
    color: {t.muted};
}}
QMenu::separator {{
    height: 1px;
    background: {t.border};
    margin: 4px 8px;
}}
QToolTip {{
    background: {t.surface_alt};
    color: {t.ink};
    border: 1px solid {t.border_strong};
    padding: 5px 9px;
    border-radius: 7px;
}}
"""


STYLESHEET = build_stylesheet(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)

__all__ = [
    "ThemePalette", "AccentSpec", "ActiveTheme",
    "THEMES", "ACCENTS", "DEFAULT_THEME_ID", "DEFAULT_ACCENT_ID",
    "resolve_theme", "apply_palette", "apply_dark_palette", "build_stylesheet",
    "STYLESHEET", "BG", "SURFACE", "SURFACE_ALT", "SURFACE_HOVER",
    "BORDER", "INK", "INK_SOFT", "MUTED", "ACCENT", "DANGER", "SUCCESS", "WARN",
    "FONT_FAMILY", "MONO_FAMILY", "FONT_SIZE",
]
