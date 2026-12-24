"""Formatting orchestrator: raw -> rules -> style -> replacements.

Always preserves raw text. Editing is fully deterministic and offline: no
LLM, Ollama, or other local/remote text-generation model is used.
"""

from __future__ import annotations

from dataclasses import dataclass

from .rules import RuleConfig, apply_rules
from .style import apply_replacements, apply_style, normalize_style


@dataclass
class FormatResult:
    final_text: str
    raw_text: str
    method: str  # raw | rules
    warnings: list[str]
    style: str = "natural"


class TextEditor:
    def __init__(
        self,
        cfg: RuleConfig | None = None,
        rules_enabled: bool = True,
        context: str | None = None,
        style: str = "natural",
        replacements: dict[str, str] | None = None,
    ) -> None:
        self.cfg = cfg or RuleConfig()
        self.rules_enabled = rules_enabled
        self.context = context
        self.style = normalize_style(style)
        self.replacements: dict[str, str] = dict(replacements or {})

    def edit(
        self,
        raw: str,
        *,
        context: str | None = None,
        style: str | None = None,
    ) -> tuple[str, str, list[str]]:
        # ``context`` is accepted for interface compatibility; deterministic
        # cleanup does not use surrounding text.
        _ = context or self.context
        active_style = normalize_style(style if style is not None else self.style)

        # Deterministic rules (optional) + tone/style transform + custom dictionary
        if self.rules_enabled:
            rules_result = apply_rules(raw, self.cfg)
            base_text = apply_style(rules_result.final_text, active_style)
            base_text = apply_replacements(base_text, self.replacements)
            base_method = "rules"
            base_warnings = list(rules_result.warnings)
        else:
            base_text = raw.strip()
            # Still apply explicit tone rewrite if user selected a non-natural style
            if active_style != "natural":
                base_text = apply_style(base_text, active_style)
            base_text = apply_replacements(base_text, self.replacements)
            base_method = "raw"
            base_warnings = []

        return base_text, base_method, base_warnings


__all__ = ["TextEditor", "FormatResult"]
