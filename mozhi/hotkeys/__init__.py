"""Hotkeys package public API."""

from .win_hook import HotkeyService, PUSH_TO_TALK, HANDS_FREE, CANCEL
from .chords import (
    Chord,
    ShortcutPreset,
    parse_chord,
    SHORTCUT_PRESETS,
    DEFAULT_PRESET_ID,
    get_shortcut_preset,
    list_shortcut_presets,
    DEFAULT_CHORDS,
)

__all__ = [
    "HotkeyService",
    "PUSH_TO_TALK",
    "HANDS_FREE",
    "CANCEL",
    "Chord",
    "ShortcutPreset",
    "parse_chord",
    "SHORTCUT_PRESETS",
    "DEFAULT_PRESET_ID",
    "get_shortcut_preset",
    "list_shortcut_presets",
    "DEFAULT_CHORDS",
]
