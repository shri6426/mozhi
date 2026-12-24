"""Editing package public API."""

from .formatter import TextEditor, FormatResult
from .llm import OllamaEditor, OllamaConfig, CircuitBreaker, is_loopback_url
from .rules import RuleConfig, apply_rules, EditResult
from .prompts import build_cleanup_prompt, build_names_prompt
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
    "OllamaEditor", "OllamaConfig", "CircuitBreaker", "is_loopback_url",
    "RuleConfig", "apply_rules", "EditResult",
    "build_cleanup_prompt", "build_names_prompt",
    "StyleSpec", "STYLES", "STYLE_IDS", "STYLE_MAP",
    "normalize_style", "get_style", "apply_style", "apply_replacements",
]
