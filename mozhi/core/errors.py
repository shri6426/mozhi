"""Typed error taxonomy with user-facing messages.

Errors never include transcript/clipboard/secret content in logs.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MozhiError:
    code: str
    user_message: str
    automatic_action: str
    retryable: bool = False


# Registry: code -> MozhiError
ERRORS: dict[str, MozhiError] = {
    "MIC_UNAVAILABLE": MozhiError(
        code="MIC_UNAVAILABLE",
        user_message="Microphone unavailable. Check the selected device in Settings.",
        automatic_action="Open mic settings on click; no capture.",
        retryable=True,
    ),
    "MIC_LOST": MozhiError(
        code="MIC_LOST",
        user_message="Microphone disconnected. Nothing was inserted.",
        automatic_action="Discard partial audio; notify user.",
        retryable=False,
    ),
    "MODEL_MISSING": MozhiError(
        code="MODEL_MISSING",
        user_message="Speech model not installed. Open Models to download or import one.",
        automatic_action="Offer Models page; no network auto-start.",
        retryable=True,
    ),
    "HOTKEY_FAILED": MozhiError(
        code="HOTKEY_FAILED",
        user_message="Global shortcuts could not be registered. Another app may be blocking them; restart MOZHI.",
        automatic_action="Keep UI/tray buttons working; show error.",
        retryable=True,
    ),
    "EMPTY_TEXT": MozhiError(
        code="EMPTY_TEXT",
        user_message="Nothing to insert — the transcript was empty.",
        automatic_action="Show result panel only.",
        retryable=False,
    ),
    "NO_TARGET": MozhiError(
        code="NO_TARGET",
        user_message="No text field has focus. Click where you want the text, then use Re-insert.",
        automatic_action="Keep text in the result panel.",
        retryable=True,
    ),
    "INSERT_ERROR": MozhiError(
        code="INSERT_ERROR",
        user_message="Text could not be inserted. It is available in the MOZHI window.",
        automatic_action="Keep text in the result panel.",
        retryable=True,
    ),
    "INTERNAL": MozhiError(
        code="INTERNAL",
        user_message="Something went wrong inside MOZHI. The details are in the log file.",
        automatic_action="Log and reset to idle.",
        retryable=True,
    ),
    "MODEL_LOAD_FAILED": MozhiError(
        code="MODEL_LOAD_FAILED",
        user_message="Could not load the speech model. Re-download or choose another model.",
        automatic_action="Verify hash; quarantine on mismatch.",
        retryable=False,
    ),
    "NO_SPEECH": MozhiError(
        code="NO_SPEECH",
        user_message="No speech detected.",
        automatic_action="Insert nothing; no history text.",
        retryable=False,
    ),
    "TOO_SHORT": MozhiError(
        code="TOO_SHORT",
        user_message="Hold to talk — tap was too short.",
        automatic_action="Cancel with subtle hint.",
        retryable=False,
    ),
    "ASR_ERROR": MozhiError(
        code="ASR_ERROR",
        user_message="Transcription failed. Try a shorter clip or smaller model.",
        automatic_action="Unload/reload once if OOM; no insert.",
        retryable=True,
    ),
    "LLM_UNAVAILABLE": MozhiError(
        code="LLM_UNAVAILABLE",
        user_message="Local polish unavailable — inserted rules-based text.",
        automatic_action="Fallback to rules; circuit breaker.",
        retryable=False,
    ),
    "FOCUS_CHANGED": MozhiError(
        code="FOCUS_CHANGED",
        user_message="Focus changed, so MOZHI copied the text instead of inserting it.",
        automatic_action="Copy to clipboard; no paste.",
        retryable=False,
    ),
    "SECURE_FIELD": MozhiError(
        code="SECURE_FIELD",
        user_message="This looks like a secure field. Insertion blocked.",
        automatic_action="No clipboard auto-copy; explicit copy button only.",
        retryable=False,
    ),
    "ELEVATED_TARGET": MozhiError(
        code="ELEVATED_TARGET",
        user_message="This window runs as administrator. MOZHI cannot insert here; text copied.",
        automatic_action="Copy (if allowed) or show copy button; no elevation.",
        retryable=False,
    ),
    "CLIPBOARD_BUSY": MozhiError(
        code="CLIPBOARD_BUSY",
        user_message="Could not access the clipboard. Text is in the result panel.",
        automatic_action="Try typing fallback if enabled; otherwise keep result.",
        retryable=True,
    ),
    "CLIPBOARD_RESTORE_FAILED": MozhiError(
        code="CLIPBOARD_RESTORE_FAILED",
        user_message="Text inserted, but the previous clipboard could not be restored.",
        automatic_action="Clear transcript from clipboard; log status.",
        retryable=False,
    ),
    "PASTE_FAILED": MozhiError(
        code="PASTE_FAILED",
        user_message="Paste may not have worked. Text is in the result panel.",
        automatic_action="No automatic retry by default.",
        retryable=True,
    ),
    "CLIPBOARD_UNSAFE": MozhiError(
        code="CLIPBOARD_UNSAFE",
        user_message="Your clipboard has non-text or rich content, so it was left untouched. Enable typing fallback to insert without changing the clipboard.",
        automatic_action="Do not modify clipboard; require typing fallback.",
        retryable=False,
    ),
    "DB_ERROR": MozhiError(
        code="DB_ERROR",
        user_message="History could not be saved. Dictation will still work.",
        automatic_action="Insertion still succeeds; show warning.",
        retryable=False,
    ),
    "UPDATE_FAILED": MozhiError(
        code="UPDATE_FAILED",
        user_message="Update could not be verified. MOZHI was not changed.",
        automatic_action="Keep old version running.",
        retryable=False,
    ),
}


def lookup(code: str) -> MozhiError:
    return ERRORS.get(code, MozhiError(code=code, user_message="An error occurred.", automatic_action="Retry or contact support.", retryable=False))
