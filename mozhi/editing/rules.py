"""Deterministic cleanup rules (toggleable, inspectable, reversible).

Rules never change the meaning; they only normalize formatting and remove
obvious disfluencies. Raw text is always preserved.

Filler policy (deliberately conservative):
  * Hesitation sounds ("um", "uh", "erm", "hmm", ...) are removed wherever
    they stand alone as words.
  * Discourse words that are also real words ("so", "well", "like", "right",
    "actually", ...) are removed ONLY when set off by commas (", actually,")
    or opening a sentence with a comma ("Well, ..."). "I like pizza" and
    "turn right" are never touched.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .style import fix_pronoun_i


@dataclass
class RuleConfig:
    whitespace: bool = True
    punctuation_spacing: bool = True
    casing: bool = True
    fillers: bool = True
    disfluency: bool = True
    spoken_punctuation: bool = True
    numbers: bool = True
    lists: bool = True
    capitalize_sentences: bool = True


# Hesitation sounds: never meaningful words on their own.
HESITATIONS = ("um", "umm", "uh", "uhh", "erm", "hmm", "hm", "er", "ah")

# Words/phrases that are fillers only in a disfluency position.
DISCOURSE_FILLERS = (
    "you know", "i mean", "actually", "basically", "literally",
    "so", "well", "right", "okay", "like",
)

# Backwards-compatible union (informational; used by docs/tests).
FILLERS = set(HESITATIONS) | set(DISCOURSE_FILLERS)

# Simple self-correction patterns: removes the interjection ("no wait", "i mean",
# "rather", "actually", "sorry", "scratch that") with or without surrounding commas.
CORRECTION_PATTERNS = [
    re.compile(r",\s*(no wait|i mean|rather|actually|sorry|scratch that),?\s*", re.I),
    re.compile(r"\s+(no wait|scratch that),?\s+", re.I),
]

_HES = "|".join(sorted(HESITATIONS, key=len, reverse=True))
# hesitation with optional surrounding commas/whitespace
_HESITATION_RE = re.compile(rf"(?i)(?:\s*,\s*)?\b(?:{_HES})\b(?:\s*,\s*)?")

_DISC = "|".join(re.escape(f) for f in sorted(DISCOURSE_FILLERS, key=len, reverse=True))
# ", actually," / ", you know," inside a sentence
_DISCOURSE_MID_RE = re.compile(rf"(?i),\s*(?:{_DISC})\s*,")
# "Well, ..." / "So, ..." at the start of the text or of a sentence
_DISCOURSE_START_RE = re.compile(rf"(?i)(^|(?<=[.!?]\s)|(?<=\n))(?:{_DISC}),\s*")

REPEATED_WORD_RE = re.compile(r"\b(\w+)\s+\1\b", re.I)
# Legitimate repeated words that should not be collapsed.
_KEEP_REPEATS = frozenset({"had", "that", "very", "far", "long", "bye", "ha", "no"})

# Spoken punctuation tokens -> symbols (only when spoken_punctuation enabled).
# Ambiguous English words ("period", "comma", "colon", "new line", ...) are
# heavily guarded so ordinary prose is never corrupted. Examples that must stay
# untouched: "The training period was hard.", "a comma-separated list",
# "a new line of products", "colon cancer", "root cause".
_PERIOD_BEFORE_GUARD = (
    "a", "an", "the", "this", "that", "these", "those", "my", "your", "his",
    "her", "our", "their", "its", "time", "grace", "trial", "pay", "billing",
    "notice", "waiting", "long", "short", "training", "probation",
    "probationary", "incubation", "gestation", "rest", "recovery", "cooling",
    "warming", "heating", "testing", "school", "holiday", "tax", "warranty",
    "guarantee", "subscription", "transition", "adjustment", "settlement",
    "repayment", "interest", "lock", "menstrual", "colonial", "romantic",
    "baroque", "classical", "historical", "qualifying", "vesting",
    "assessment", "evaluation", "review", "extension", "renewal",
    "cancellation", "academic", "fiscal", "reporting", "accounting",
    "payback", "payoff", "honeymoon", "sabbatical", "lease", "rent",
    "promotional", "introductory", "wait", "turnaround", "lead", "delivery",
)
_PERIOD_AFTER_GUARD = (
    "of", "in", "for", "was", "were", "is", "are", "has", "have", "had",
    "ended", "ends", "end", "will", "would", "can", "could", "should", "may",
    "might", "must", "seems", "seemed", "lasts", "lasted", "continued",
    "continues", "when", "where", "which", "that", "who", "and", "or", "but",
    "while", "because", "so", "as", "if", "unless", "until", "before",
    "after", "during", "without", "with", "to", "from", "by", "at", "on",
)
_PERIOD_PREV_LOOKBEHIND = "".join(
    rf"(?<!{re.escape(w)}\s)" for w in sorted(_PERIOD_BEFORE_GUARD, key=len, reverse=True)
)
_PERIOD_NEXT_GUARD = "|".join(
    re.escape(w) for w in sorted(_PERIOD_AFTER_GUARD, key=len, reverse=True)
)

SPOKEN_PUNCT = [
    (r"\bnew paragraph\b", "\n\n"),
    (r"\bnew line\b(?!\s+(?:of|in|for|item|product|products|business)\b)|\bnewline\b", "\n"),
    (r"(?<!a\s)(?<!the\s)\bfull stop\b", "."),
    (rf"{_PERIOD_PREV_LOOKBEHIND}\bperiod\b(?!\s*[-–—])(?!\s+(?:{_PERIOD_NEXT_GUARD})\b)", "."),
    (r"\bcomma\b(?!\s*[-–—])(?!\s+(?:separated|delimited|spliced|separating)\b)", ","),
    (r"\bquestion mark\b", "?"),
    (r"\bexclamation mark\b|\bexclamation point\b", "!"),
    (r"\bopen quote\b", '"'),
    (r"\bclose quote\b", '"'),
    (r"\bopen paren\b|\bopen parenthesis\b", "("),
    (r"\bclose paren\b|\bclose parenthesis\b", ")"),
    (r"(?<!the\s)(?<!a\s)\bcolon\b(?!\s*[-–—])(?!\s+(?:is|was|can|cancer|health|separated|delimited)\b)", ":"),
    (r"\bsemicolon\b(?!\s*[-–—])(?!\s+(?:separated|delimited)\b)", ";"),
]


@dataclass
class EditResult:
    final_text: str
    method: str  # raw | rules | llm | rules_fallback
    warnings: list[str] = field(default_factory=list)
    elapsed_ms: int = 0


def _collapse_whitespace(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Preserve single intentional blank lines (from "new paragraph") while
    # normalizing horizontal whitespace.
    raw_lines = text.split("\n")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw_lines]
    # Remove leading/trailing empty lines and collapse 3+ newlines to 2.
    joined = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", joined)


def _fix_punctuation_spacing(text: str) -> str:
    # space before punctuation -> remove
    text = re.sub(r"[ \t]+([,.;:!?])", r"\1", text)
    # "end.Start" -> "end. Start" (only before an uppercase letter so that
    # "example.com" and "3.14" are left alone)
    text = re.sub(r"([.!?])([A-Z])", r"\1 \2", text)
    # "a,b" / "a;b" / "a:b" -> "a, b" (letters only: protects times like 4:30)
    text = re.sub(r"([,;:])([A-Za-z])", r"\1 \2", text)
    # multiple commas left over from removed words
    text = re.sub(r",\s*,+", ",", text)
    # stray space directly before newline
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text


def _remove_fillers(text: str) -> str:
    # Hesitations (with an adjacent comma if present)
    text = _HESITATION_RE.sub(" ", text)
    # Discourse fillers only in comma-set-off positions
    text = _DISCOURSE_START_RE.sub(r"\1", text)
    text = _DISCOURSE_MID_RE.sub(", ", text)
    text = _collapse_whitespace(text)
    text = re.sub(r"^,\s*", "", text)
    return text


def _resolve_corrections(text: str) -> str:
    # "Tuesday, no wait, Wednesday" -> "Tuesday, Wednesday" (best effort)
    for pat in CORRECTION_PATTERNS:
        text = pat.sub(", ", text)
    return _collapse_whitespace(text)


def _remove_repeated_words(text: str) -> str:
    # "is is" -> "is" (immediate duplicates only, keeping valid doubles like "had had")
    def _repl(m: re.Match[str]) -> str:
        word = m.group(1)
        if word.lower() in _KEEP_REPEATS:
            return m.group(0)
        return word

    prev = None
    while True:
        new = REPEATED_WORD_RE.sub(_repl, text)
        if new == text or new == prev:
            break
        prev = text
        text = new
    return text


def _apply_spoken_punctuation(text: str) -> str:
    for pattern, repl in SPOKEN_PUNCT:
        text = re.sub(pattern, repl, text, flags=re.I)
    return text


def _basic_numbers(text: str) -> str:
    # Conservative on purpose: ASR already emits digits; do not rewrite words.
    return text


def _capitalize_sentences(text: str) -> str:
    if not text:
        return text
    out_chars = list(text)
    n = len(out_chars)
    cap = True
    for i, ch in enumerate(out_chars):
        if ch == "\n":
            cap = True
        elif ch in ".!?" and (i + 1 >= n or out_chars[i + 1].isspace()):
            # Require whitespace after .!? so URLs (example.com) and decimals (3.14) stay intact.
            cap = True
        elif cap and ch.isalpha():
            out_chars[i] = ch.upper()
            cap = False
        elif cap and not ch.isspace() and ch not in "\"'([":
            cap = False
    return fix_pronoun_i("".join(out_chars))


def apply_rules(raw: str, cfg: RuleConfig | None = None) -> EditResult:
    t0 = time.perf_counter()
    cfg = cfg or RuleConfig()
    text = raw.strip()
    if cfg.spoken_punctuation:
        text = _apply_spoken_punctuation(text)
    if cfg.disfluency:
        text = _resolve_corrections(text)
        text = _remove_repeated_words(text)
    if cfg.fillers:
        text = _remove_fillers(text)
    if cfg.whitespace:
        text = _collapse_whitespace(text)
    if cfg.punctuation_spacing:
        text = _fix_punctuation_spacing(text)
    if cfg.casing and cfg.capitalize_sentences:
        text = _capitalize_sentences(text)
    if cfg.numbers:
        text = _basic_numbers(text)
    text = text.strip()
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return EditResult(final_text=text, method="rules", warnings=[], elapsed_ms=elapsed_ms)


__all__ = [
    "RuleConfig", "EditResult", "apply_rules", "FILLERS", "HESITATIONS",
    "DISCOURSE_FILLERS", "SPOKEN_PUNCT",
]
