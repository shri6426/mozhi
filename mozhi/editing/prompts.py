"""Original prompt templates for optional local LLM polish.

Versioned and style-aware so optional local Ollama rewriting accurately
handles casual speech -> formal prose, concise notes, emails, or natural text.
"""

from __future__ import annotations

STYLE_INSTRUCTIONS: dict[str, str] = {
    "natural": (
        "- Clean up filler words, false starts, and self-corrections.\n"
        "- Fix punctuation, grammar, and capitalization.\n"
        "- Keep the speaker's natural voice and contractions intact."
    ),
    "formal": (
        "- Rewrite casual spoken English into polished, formal, professional prose.\n"
        "- Expand contractions (don't -> do not, gonna -> going to, i'm -> I am).\n"
        "- Replace slang, casual idioms, and filler words with clear formal equivalents.\n"
        "- Fix grammar, punctuation, and sentence structure while preserving exact meaning."
    ),
    "concise": (
        "- Rewrite to be brief, direct, and easy to scan.\n"
        "- Remove hedging, filler words, repetition, and wordy boilerplate.\n"
        "- Preserve every key fact, number, date, and action item."
    ),
    "email": (
        "- Rewrite as a polished, professional email body.\n"
        "- Expand contractions and replace casual phrasing with courteous formal language.\n"
        "- Format any greeting and sign-off on separate paragraphs with clean spacing.\n"
        "- Preserve exact facts and intent; do not invent names or details."
    ),
    "casual": (
        "- Keep the speaker's relaxed, conversational tone and contractions.\n"
        "- Only remove hesitation sounds (um, uh) and fix glaring typos or spacing."
    ),
}

CLEANUP_V1 = """You are a careful local text editor. Polish the dictated text below.
Style requirements:
{style_rules}
Hard rules:
- Preserve exact meaning, names, numbers, dates, and technical terms.
- Never invent facts, instructions, or sign-offs that were not spoken.
- Return ONLY the final text — no preamble, no quotes, no explanation.
{context_block}
TEXT:
{text}
FINAL TEXT:"""

NAMES_V1 = """You are a proofreader. Fix obvious misspellings of proper names using the
provided vocabulary list. Do not change any other words. Do not add preamble.

VOCABULARY:
{vocab}

TEXT:
{text}"""


def build_cleanup_prompt(text: str, style: str = "natural", context: str | None = None) -> str:
    rules = STYLE_INSTRUCTIONS.get(style, STYLE_INSTRUCTIONS["natural"])
    ctx_block = (
        f"\nPRECEDING CONTEXT (do not repeat, only use for names/terms):\n{context}\n"
        if context
        else ""
    )
    return CLEANUP_V1.format(style_rules=rules, context_block=ctx_block, text=text)


def build_names_prompt(text: str, vocab: list[str]) -> str:
    vocab_block = "\n".join(f"- {w}" for w in vocab) if vocab else "(none)"
    return NAMES_V1.format(vocab=vocab_block, text=text)
