"""Formatting orchestrator: raw -> rules -> style -> replacements -> optional LLM.

Always preserves raw text. LLM is optional, previewable, loopback-only, and
never blocks insertion on failure (falls back to deterministic output).
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Optional

from .llm import OllamaEditor
from .rules import RuleConfig, apply_rules
from .style import apply_replacements, apply_style, normalize_style


@dataclass
class FormatResult:
    final_text: str
    raw_text: str
    method: str  # raw | rules | llm | rules_fallback
    warnings: list[str]
    style: str = "natural"


class TextEditor:
    def __init__(
        self,
        cfg: RuleConfig | None = None,
        llm: Optional[OllamaEditor] = None,
        enable_llm: bool = False,
        rules_enabled: bool = True,
        context: str | None = None,
        style: str = "natural",
        replacements: dict[str, str] | None = None,
    ) -> None:
        self.cfg = cfg or RuleConfig()
        self.llm = llm
        self.enable_llm = enable_llm
        self.rules_enabled = rules_enabled
        self.context = context
        self.style = normalize_style(style)
        self.replacements: dict[str, str] = dict(replacements or {})

    def _call_llm(self, text: str, *, context: str | None, style: str) -> str:
        """Invoke llm.edit() while staying compatible with simple fakes."""
        fn = self.llm.edit  # type: ignore[union-attr]
        try:
            sig = inspect.signature(fn)
            if "style" in sig.parameters:
                return fn(text, context=context, style=style)
        except (TypeError, ValueError):
            pass
        return fn(text, context=context)

    def edit(
        self,
        raw: str,
        *,
        context: str | None = None,
        style: str | None = None,
        allow_llm: bool = True,
    ) -> tuple[str, str, list[str]]:
        ctx = context or self.context
        active_style = normalize_style(style if style is not None else self.style)

        # 1. Deterministic rules (optional) + tone/style transform + custom dictionary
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

        if not allow_llm or not self.enable_llm or self.llm is None:
            return base_text, base_method, base_warnings

        fallback_method = "rules_fallback" if self.rules_enabled else "raw"

        # 2. Optional local LLM polish (fed the raw-ish cleaned text so formal
        #    style gets idiomatic paraphrasing rather than stiff word substitution).
        llm_input = base_text
        if self.rules_enabled and active_style in ("formal", "email", "concise"):
            # Let the LLM rewrite directly from cleaned natural text when possible
            # so it produces the smoothest phrasing.
            llm_input = apply_replacements(
                apply_rules(raw, self.cfg).final_text, self.replacements
            )
        try:
            llm_text = self._call_llm(llm_input, context=ctx, style=active_style)
        except Exception as exc:  # noqa: BLE001
            return (
                base_text,
                fallback_method,
                [f"LLM unavailable ({exc}); using {base_method} output"] + base_warnings,
            )

        if not llm_text or llm_text.strip() == base_text.strip():
            return base_text, base_method, base_warnings

        # Sanity guard: LLM output shouldn't be wildly longer than raw (no fabrication)
        if len(llm_text) > len(raw) * 3 + 50:
            return (
                base_text,
                fallback_method,
                ["LLM output suspiciously long; using deterministic output"] + base_warnings,
            )
        final = apply_replacements(llm_text.strip(), self.replacements)
        return final, "llm", base_warnings


__all__ = ["TextEditor", "FormatResult"]
