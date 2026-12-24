"""Writing style / tone transformation engine (offline, deterministic).

Transforms casual spoken dictation into polished text matching the chosen style:
  - natural: Clean & natural (keeps contractions and everyday voice)
  - formal:  Formal & professional (expands contractions, upgrades slang/casual
             phrases, strips conversational fillers, ensures clean punctuation)
  - concise: Concise & direct (trims hedging and wordy boilerplate phrases)
  - email:   Email-ready (formal tone + clean greeting/sign-off paragraph breaks)
  - casual:  Casual & minimal (hesitations removed, natural phrasing preserved)

Zero network, zero dependencies, and fully deterministic. No LLM, Ollama, or
other local/remote text-generation model is used for style rewriting.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class StyleSpec:
    id: str
    label: str
    short_label: str
    description: str


STYLES: tuple[StyleSpec, ...] = (
    StyleSpec(
        id="natural",
        label="Natural",
        short_label="NATURAL",
        description="Clean punctuation and filler removal while keeping your natural voice.",
    ),
    StyleSpec(
        id="formal",
        label="Formal",
        short_label="FORMAL",
        description="Turns casual speech into polished, professional writing (no slang or contractions).",
    ),
    StyleSpec(
        id="concise",
        label="Concise",
        short_label="CONCISE",
        description="Removes hedging and wordy phrases for crisp, direct sentences.",
    ),
    StyleSpec(
        id="email",
        label="Email",
        short_label="EMAIL",
        description="Formal tone with clean paragraph breaks around greetings and sign-offs.",
    ),
    StyleSpec(
        id="casual",
        label="Casual",
        short_label="CASUAL",
        description="Minimal cleanup — strips only um/uh sounds and keeps relaxed phrasing.",
    ),
)

STYLE_IDS: tuple[str, ...] = tuple(s.id for s in STYLES)
STYLE_MAP: dict[str, StyleSpec] = {s.id: s for s in STYLES}


def normalize_style(style: str | None) -> str:
    if not style:
        return "natural"
    s = style.strip().lower()
    return s if s in STYLE_MAP else "natural"


def get_style(style: str | None) -> StyleSpec:
    return STYLE_MAP[normalize_style(style)]


# ------------------------------------------------------------------ helpers
def _preserve_case(match_text: str, replacement: str) -> str:
    """Match basic capitalization (ALL CAPS, Title Case, lowercase)."""
    if not replacement:
        return replacement
    if match_text.isupper() and len(match_text) > 1 and match_text.isalpha():
        return replacement.upper()
    if match_text[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _apply_pairs(text: str, pairs: list[tuple[re.Pattern[str], str]]) -> str:
    for pat, repl in pairs:
        if repl == "":
            text = pat.sub("", text)
        else:
            text = pat.sub(lambda m, r=repl: _preserve_case(m.group(0), r), text)
    return text


def _compile_word_pairs(mapping: list[tuple[str, str]]) -> list[tuple[re.Pattern[str], str]]:
    """Compile phrase/word replacements longest-first with safe word boundaries."""
    # Sort longest first so multi-word phrases win over substrings.
    ordered = sorted(mapping, key=lambda kv: len(kv[0]), reverse=True)
    out: list[tuple[re.Pattern[str], str]] = []
    for src, dst in ordered:
        # Handle apostrophes (straight or curly) inside contractions.
        escaped = re.escape(src).replace("'", "['\u2019]")
        pat = re.compile(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", re.IGNORECASE)
        out.append((pat, dst))
    return out


# ------------------------------------------------------------------ pronoun I
_PRONOUN_I_RE = re.compile(r"(?<![A-Za-z0-9_'])i(?=['\u2019](?:m|ve|ll|d)\b|(?![A-Za-z0-9_']))")


def fix_pronoun_i(text: str) -> str:
    """Capitalize standalone lowercase pronoun 'i' and its contractions."""
    return _PRONOUN_I_RE.sub("I", text)


# ------------------------------------------------------------------ formal maps
# Ordered: contractions & informal spoken reductions first.
_CONTRACTIONS: list[tuple[str, str]] = [
    ("can't", "cannot"),
    ("won't", "will not"),
    ("shan't", "shall not"),
    ("ain't", "is not"),
    ("don't", "do not"),
    ("doesn't", "does not"),
    ("didn't", "did not"),
    ("isn't", "is not"),
    ("aren't", "are not"),
    ("wasn't", "was not"),
    ("weren't", "were not"),
    ("haven't", "have not"),
    ("hasn't", "has not"),
    ("hadn't", "had not"),
    ("couldn't", "could not"),
    ("shouldn't", "should not"),
    ("wouldn't", "would not"),
    ("mustn't", "must not"),
    ("needn't", "need not"),
    ("mightn't", "might not"),
    ("i'm", "I am"),
    ("i've", "I have"),
    ("i'll", "I will"),
    ("i'd", "I would"),
    ("you're", "you are"),
    ("you've", "you have"),
    ("you'll", "you will"),
    ("you'd", "you would"),
    ("we're", "we are"),
    ("we've", "we have"),
    ("we'll", "we will"),
    ("we'd", "we would"),
    ("they're", "they are"),
    ("they've", "they have"),
    ("they'll", "they will"),
    ("they'd", "they would"),
    ("it's", "it is"),
    ("it'll", "it will"),
    ("that's", "that is"),
    ("that'll", "that will"),
    ("there's", "there is"),
    ("there'll", "there will"),
    ("here's", "here is"),
    ("what's", "what is"),
    ("who's", "who is"),
    ("where's", "where is"),
    ("when's", "when is"),
    ("how's", "how is"),
    ("he's", "he is"),
    ("she's", "she is"),
    ("he'll", "he will"),
    ("she'll", "she will"),
    ("he'd", "he would"),
    ("she'd", "she would"),
    ("let's", "let us"),
    ("y'all", "you all"),
    ("ma'am", "madam"),
    ("o'clock", "o'clock"),
]

_FORMAL_PHRASES: list[tuple[str, str]] = [
    # Spoken reductions & contractions without apostrophes
    ("gonna", "going to"),
    ("wanna", "want to"),
    ("gotta", "need to"),
    ("outta", "out of"),
    ("coulda", "could have"),
    ("shoulda", "should have"),
    ("woulda", "would have"),
    ("musta", "must have"),
    ("lemme", "let me"),
    ("gimme", "give me"),
    ("dunno", "do not know"),
    ("hafta", "have to"),
    ("oughta", "ought to"),
    ("kinda", "somewhat"),
    ("sorta", "somewhat"),
    # "kind of" / "sort of" / "a bit" are deliberately NOT rewritten: they are
    # ordinary noun phrases ("what kind of car", "a bit of time") far too often.
    ("lots of", "numerous"),
    ("a lot of", "many"),
    ("tons of", "a large number of"),
    ("a bunch of", "several"),
    # Casual slang / text shorthand
    ("tysm", "thank you very much"),
    ("thx", "thank you"),
    ("thanks a lot", "thank you very much"),
    ("thanks so much", "thank you very much"),
    ("thanks", "thank you"),
    ("thank u", "thank you"),
    ("pls", "please"),
    ("plz", "please"),
    ("asap", "as soon as possible"),
    ("btw", "by the way"),
    ("fyi", "for your information"),
    ("tbh", "to be honest"),
    ("imo", "in my opinion"),
    ("imho", "in my opinion"),
    ("idk", "I do not know"),
    ("rn", "currently"),
    ("tmrw", "tomorrow"),
    ("tmr", "tomorrow"),
    ("msg", "message"),
    ("msgs", "messages"),
    ("doc", "document"),
    ("docs", "documents"),
    ("info", "information"),
    ("np", "no problem"),
    ("no worries", "no problem"),
    ("my bad", "my apologies"),
    ("sorry about that", "I apologize for that"),
    ("sorry for the delay", "I apologize for the delay"),
    ("yeah", "yes"),
    ("yep", "yes"),
    ("yup", "yes"),
    ("nope", "no"),
    ("nah", "no"),
    ("ok", "okay"),
    ("u", "you"),
    ("ur", "your"),
    ("hey guys", "hello everyone"),
    ("hi guys", "hello everyone"),
    ("you guys", "you all"),
    ("hey", "hello"),
    ("yo", "hello"),
    # Casual verbs & phrases -> professional equivalents
    ("hit me up", "please contact me"),
    ("shoot me an email", "please send me an email"),
    ("drop me a line", "please contact me"),
    ("circle back", "follow up"),
    ("touch base", "connect"),
    ("get back to you", "follow up with you"),
    ("reach out to", "contact"),
    ("reach out", "contact"),
    ("figure out", "resolve"),
    ("find out", "determine"),
    ("make sure", "ensure"),
    ("set up", "arrange"),
    ("check out", "review"),
    ("look into", "investigate"),
    ("talk about", "discuss"),
    ("go over", "review"),
    ("bring up", "mention"),
    ("let me know", "please let me know"),
    ("can you", "could you"),
    ("if you can", "if possible"),
    ("got it", "understood"),
    ("sounds good", "that sounds agreeable"),
    ("sounds great", "that sounds excellent"),
    ("awesome", "excellent"),
    ("stuff", "items"),
    ("kids", "children"),
    ("til", "until"),
    ("till", "until"),
    # Only unambiguous reductions become "because". Plain "cause" is left alone
    # so "root cause", "cause and effect", and "cause problems" stay intact.
    ("'cause", "because"),
    ("cuz", "because"),
    ("coz", "because"),
    ("bcoz", "because"),
    ("ya", "you"),
]

# Standalone casual discourse openers stripped in formal mode (only at start of text/sentence).
_FORMAL_OPENERS_RE = re.compile(
    r"(?i)(^|(?<=[.!?]\s)|(?<=\n))(?:so basically|basically|honestly|literally|"
    r"actually|to be fair|like|well|so|okay|alright|right|anyway|anyways|yo|bro|dude|man|look)"
    r"(?:,\s*|\s+(?=(?:i\b|we\b|you\b|they\b|he\b|she\b|it\b|the\b|this\b|that\b|please\b|could\b|would\b)))"
)

# Vocative slang tags at end/comma positions ("..., bro." / "thanks bro" / "..., mate").
_FORMAL_VOCATIVES_RE = re.compile(
    r"(?i)(?:,\s*|\s+)(?:bro|bruh|dude|mate|bud|buddy|fam)(?=\s*(?:[.!?,\n]|$))"
)

# Mid-sentence casual fillers ("... like ..." when clearly filler, ", you know," etc.)
_FORMAL_MID_FILLERS_RE = re.compile(
    r"(?i),\s*(?:honestly|literally|basically|actually|you know|i mean|to be honest|at the end of the day)\s*,"
)

# Sentence-opening discourse fillers in concise mode. Requiring the comma keeps
# real emphasis such as "I literally ran five miles." intact.
_CONCISE_OPENER_RE = re.compile(
    r"(?i)(^|(?<=[.!?]\s)|(?<=\n))(?:basically|actually|literally|honestly)\s*,\s*"
)

# Wordy phrases trimmed in concise mode.
_CONCISE_PHRASES: list[tuple[str, str]] = [
    ("due to the fact that", "because"),
    ("in the event that", "if"),
    ("for the purpose of", "for"),
    ("at this point in time", "now"),
    ("at the present time", "currently"),
    ("in order to", "to"),
    ("on a daily basis", "daily"),
    ("a large number of", "many"),
    ("a number of", "several"),
    ("in addition to", "besides"),
    ("with regard to", "regarding"),
    ("in reference to", "regarding"),
    ("with respect to", "regarding"),
    ("is able to", "can"),
    ("are able to", "can"),
    ("has the ability to", "can"),
    ("have the ability to", "can"),
    ("it is important to note that", ""),
    ("i just wanted to let you know that", ""),
    ("i just wanted to say that", ""),
    ("i just wanted to reach out and", ""),
    ("i just wanted to", ""),
    ("i think that maybe", "perhaps"),
    ("if you could possibly", "please"),
    # basically/actually/literally/honestly are handled only in comma-set-off
    # discourse positions (_CONCISE_OPENER_RE / _FORMAL_MID_FILLERS_RE).
    ("gonna", "going to"),
    ("wanna", "want to"),
    ("gotta", "need to"),
    ("kinda", "somewhat"),
    ("sorta", "somewhat"),
    ("yeah", "yes"),
    ("yep", "yes"),
    ("yup", "yes"),
    ("nope", "no"),
    ("nah", "no"),
]

_CONTRACTION_PAIRS = _compile_word_pairs(_CONTRACTIONS)
_FORMAL_PHRASE_PAIRS = _compile_word_pairs(_FORMAL_PHRASES)
_CONCISE_PHRASE_PAIRS = _compile_word_pairs(_CONCISE_PHRASES)

# Avoid doubling "please please" or "hello hello" after phrase upgrades.
_DOUBLE_PLEASE_RE = re.compile(r"(?i)\bplease\s+please\b")
_DOUBLE_LET_ME_KNOW_RE = re.compile(r"(?i)\bplease\s+please\s+let\s+me\s+know\b")

# Question detection for missing trailing punctuation in formal/email modes.
_QUESTION_START_RE = re.compile(
    r"(?i)^(?:could you|can you|would you|will you|do you|does|did|is it|is there|"
    r"are you|are we|are there|was it|were you|have you|has|what|when|where|why|"
    r"who|which|how|may i|shall we)\b"
)

# Greeting / sign-off formatting for email mode.
_EMAIL_GREETING_RE = re.compile(
    r"^(?P<greet>(?:hello|hi|hey|dear|good morning|good afternoon|good evening)"
    r"(?:\s+[A-Z][a-zA-Z.'-]*)?(?:\s+(?:team|everyone|all))?)[,:]?\s+(?P<body>\S)",
    re.IGNORECASE,
)
_EMAIL_SIGNOFF_RE = re.compile(
    r"\s*(?:[.!?]\s+)?(?P<sign>(?:best regards|kind regards|warm regards|regards|"
    r"sincerely|yours truly|best wishes|best|thank you(?: very much)?|cheers)"
    r"(?:\s*,?\s+[A-Z][a-zA-Z.'-]+)?)\.?$",
    re.IGNORECASE,
)


def _ensure_terminal_punctuation(text: str) -> str:
    """Add '.' or '?' to unpunctuated sentences in formal/email/concise modes."""
    if not text:
        return text
    lines = text.split("\n")
    out: list[str] = []
    for ln in lines:
        s = ln.strip()
        if not s:
            out.append("")
            continue
        if s[-1] in ".!?:;,\"')":
            out.append(s)
            continue
        # Check the last sentence fragment
        last_frag = re.split(r"[.!?]\s+", s)[-1].strip()
        # Don't punctuate bare greetings ("Hello Sarah")
        if re.match(r"(?i)^(?:hello|hi|dear|good morning|good afternoon|good evening)\b(?:\s+\S+){0,2}$", s):
            out.append(s + ",")
        elif _QUESTION_START_RE.match(last_frag) and len(last_frag.split()) >= 3:
            out.append(s + "?")
        else:
            out.append(s + ".")
    return "\n".join(out)


def _format_email_structure(text: str) -> str:
    """Put greeting and sign-off on their own paragraphs when present."""
    if "\n\n" in text:
        return text
    s = text.strip()
    m_greet = _EMAIL_GREETING_RE.match(s)
    if m_greet:
        greet = m_greet.group("greet").strip().rstrip(",:.")
        rest = s[m_greet.start("body"):].strip()
        if rest:
            greet = greet[0].upper() + greet[1:]
            s = f"{greet},\n\n{rest}"
    # Only break out a sign-off if there's meaningful body before it
    m_sign = _EMAIL_SIGNOFF_RE.search(s)
    if m_sign and m_sign.start() > 15:
        body = s[: m_sign.start()].strip()
        sign = m_sign.group("sign").strip()
        # Preserve trailing punctuation on body
        if body and body[-1] not in ".!?:":
            body += "."
        if sign:
            sign = sign[0].upper() + sign[1:]
            # Comma if sign-off has no name attached and isn't already punctuated
            if not sign.endswith((",", ".", "!")):
                words = sign.split()
                if len(words) <= 3:
                    sign += ","
            s = f"{body}\n\n{sign}"
    return s


def _tidy_spacing(text: str) -> str:
    lines = []
    for ln in text.split("\n"):
        ln = re.sub(r"[ \t]+", " ", ln).strip()
        ln = re.sub(r"[ \t]+([,.;:!?])", r"\1", ln)
        ln = re.sub(r",\s*,+", ",", ln)
        ln = re.sub(r"\.\s*,", ".", ln)
        ln = re.sub(r"^[,;]\s*", "", ln)
        lines.append(ln)
    # Collapse >2 consecutive blank lines to 1 blank line (preserve paragraph breaks)
    joined = "\n".join(lines)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def apply_style(text: str, style: str = "natural") -> str:
    """Apply the selected writing style deterministically to cleaned text."""
    s = normalize_style(style)
    if not text or not text.strip():
        return ""
    out = fix_pronoun_i(text.strip())

    if s in ("casual", "natural"):
        return _tidy_spacing(out)

    if s == "concise":
        out = _FORMAL_VOCATIVES_RE.sub("", out)
        out = _CONCISE_OPENER_RE.sub(r"\1", out)
        out = _FORMAL_MID_FILLERS_RE.sub(", ", out)
        out = _apply_pairs(out, _CONCISE_PHRASE_PAIRS)
        out = _tidy_spacing(out)
        out = _ensure_terminal_punctuation(out)
        return fix_pronoun_i(out)

    # formal and email share formal normalization
    out = _FORMAL_VOCATIVES_RE.sub("", out)
    out = _FORMAL_MID_FILLERS_RE.sub(", ", out)
    out = _FORMAL_OPENERS_RE.sub(r"\1", out)
    # Expand contractions first so "don't gonna" etc. never clash, then slang/phrases
    out = _apply_pairs(out, _CONTRACTION_PAIRS)
    out = _apply_pairs(out, _FORMAL_PHRASE_PAIRS)
    # Second pass catches newly exposed contractions like "I'd" or "cause -> because"
    out = _DOUBLE_LET_ME_KNOW_RE.sub("please let me know", out)
    out = _DOUBLE_PLEASE_RE.sub("please", out)
    # Avoid "please could you" -> "could you please" isn't needed, tidy double words
    out = re.sub(r"(?i)\bhello\s+everyone\b", "Hello everyone", out) if out.lower().startswith("hello everyone") else out
    out = _tidy_spacing(out)
    out = fix_pronoun_i(out)

    if s == "email":
        out = _format_email_structure(out)

    out = _ensure_terminal_punctuation(out)
    out = _capitalize_lines(out)
    return fix_pronoun_i(out)


def _capitalize_lines(text: str) -> str:
    """Capitalize first letter after start, sentence end, or newline."""
    if not text:
        return text
    out_chars = list(text)
    cap = True
    i = 0
    n = len(out_chars)
    while i < n:
        ch = out_chars[i]
        if ch == "\n":
            cap = True
        elif ch in ".!?" and (i + 1 >= n or out_chars[i + 1].isspace()):
            cap = True
        elif cap and ch.isalpha():
            out_chars[i] = ch.upper()
            cap = False
        elif cap and not ch.isspace() and ch not in "\"'([":
            cap = False
        i += 1
    return "".join(out_chars)


def apply_replacements(text: str, replacements: dict[str, str] | None) -> str:
    """Apply user custom dictionary find->replace rules (word-boundary, case-insensitive)."""
    if not text or not replacements:
        return text
    items = [(k.strip(), v.strip()) for k, v in replacements.items() if k and k.strip() and v and v.strip()]
    if not items:
        return text
    items.sort(key=lambda kv: len(kv[0]), reverse=True)
    for src, dst in items:
        pat = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(src)}(?![A-Za-z0-9_])", re.IGNORECASE)
        text = pat.sub(dst, text)
    return text


__all__ = [
    "StyleSpec",
    "STYLES",
    "STYLE_IDS",
    "STYLE_MAP",
    "normalize_style",
    "get_style",
    "fix_pronoun_i",
    "apply_style",
    "apply_replacements",
]
