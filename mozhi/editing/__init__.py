"""Editing package public API."""

from .formatter import TextEditor, FormatResult
from .rules import RuleConfig, apply_rules, EditResult
from .style import (
    StyleSpec,
    STYLES,
    STYLE_IDS,
    STYLE_MAP,
    normalize_style,
    get_style,
    apply_style,
    apply_replacements,
)

__all__ = [
    "TextEditor", "FormatResult",
    "RuleConfig", "apply_rules", "EditResult",
    "StyleSpec", "STYLES", "STYLE_IDS", "STYLE_MAP",
    "normalize_style", "get_style", "apply_style", "apply_replacements",
]
