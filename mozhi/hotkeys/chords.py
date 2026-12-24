"""Chord parsing, validation, and user-selectable shortcut presets."""

from __future__ import annotations

from dataclasses import dataclass

from ..platform import win as w32


@dataclass(frozen=True)
class Chord:
    name: str
    vks: frozenset[int]
    modifiers: frozenset[int]
    key: int


@dataclass(frozen=True)
class ShortcutPreset:
    id: str
    label: str
    ptt_keys: tuple[str, ...]
    hf_keys: tuple[str, ...]
    ptt_vks: frozenset[int]
    hf_vks: frozenset[int]


def parse_chord(name: str, vks: frozenset[int]) -> Chord:
    mods = frozenset(v for v in vks if v in MODIFIERS)
    key = frozenset(v for v in vks if v not in MODIFIERS)
    k = next(iter(key)) if key else 0
    return Chord(name=name, vks=vks, modifiers=mods, key=k)


MODIFIERS = frozenset({
    w32.VK_CONTROL, w32.VK_MENU, w32.VK_SHIFT, w32.VK_WIN,
})

SHORTCUT_PRESETS: dict[str, ShortcutPreset] = {
    "win_shift": ShortcutPreset(
        id="win_shift",
        label="Win + Shift",
        ptt_keys=("Win", "Shift"),
        hf_keys=("Win", "Shift", "Space"),
        ptt_vks=frozenset({w32.VK_WIN, w32.VK_SHIFT}),
        hf_vks=frozenset({w32.VK_WIN, w32.VK_SHIFT, w32.VK_SPACE}),
    ),
    "ctrl_win": ShortcutPreset(
        id="ctrl_win",
        label="Ctrl + Win",
        ptt_keys=("Ctrl", "Win"),
        hf_keys=("Ctrl", "Win", "Space"),
        ptt_vks=frozenset({w32.VK_CONTROL, w32.VK_WIN}),
        hf_vks=frozenset({w32.VK_CONTROL, w32.VK_WIN, w32.VK_SPACE}),
    ),
    "ctrl_alt": ShortcutPreset(
        id="ctrl_alt",
        label="Ctrl + Alt",
        ptt_keys=("Ctrl", "Alt"),
        hf_keys=("Ctrl", "Alt", "Space"),
        ptt_vks=frozenset({w32.VK_CONTROL, w32.VK_MENU}),
        hf_vks=frozenset({w32.VK_CONTROL, w32.VK_MENU, w32.VK_SPACE}),
    ),
    "alt_shift": ShortcutPreset(
        id="alt_shift",
        label="Alt + Shift",
        ptt_keys=("Alt", "Shift"),
        hf_keys=("Alt", "Shift", "Space"),
        ptt_vks=frozenset({w32.VK_MENU, w32.VK_SHIFT}),
        hf_vks=frozenset({w32.VK_MENU, w32.VK_SHIFT, w32.VK_SPACE}),
    ),
}

DEFAULT_PRESET_ID = "win_shift"


def get_shortcut_preset(preset_id: str | None) -> ShortcutPreset:
    if not preset_id:
        return SHORTCUT_PRESETS[DEFAULT_PRESET_ID]
    return SHORTCUT_PRESETS.get(preset_id.strip().lower(), SHORTCUT_PRESETS[DEFAULT_PRESET_ID])


def list_shortcut_presets() -> list[ShortcutPreset]:
    return list(SHORTCUT_PRESETS.values())


DEFAULT_CHORDS = {
    "ptt": parse_chord("Push-to-talk", SHORTCUT_PRESETS[DEFAULT_PRESET_ID].ptt_vks),
    "handsfree": parse_chord("Hands-free toggle", SHORTCUT_PRESETS[DEFAULT_PRESET_ID].hf_vks),
    "cancel": parse_chord("Cancel", frozenset({w32.VK_ESCAPE})),
}

__all__ = [
    "Chord",
    "ShortcutPreset",
    "parse_chord",
    "MODIFIERS",
    "SHORTCUT_PRESETS",
    "DEFAULT_PRESET_ID",
    "get_shortcut_preset",
    "list_shortcut_presets",
    "DEFAULT_CHORDS",
]
