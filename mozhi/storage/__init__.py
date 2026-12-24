"""Storage package public API."""

from .db import connect
from .repositories import (
    DictationRecord, DictationRepository,
    DictionaryEntry, DictionaryRepository,
    Snippet, SnippetRepository,
    SettingsRepository,
)
from .retention import enforce_retention, delete_all

__all__ = [
    "connect",
    "DictationRecord", "DictationRepository",
    "DictionaryEntry", "DictionaryRepository",
    "Snippet", "SnippetRepository",
    "SettingsRepository",
    "enforce_retention", "delete_all",
]
