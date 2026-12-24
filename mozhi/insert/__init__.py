"""Insertion package public API."""

from .inserter import Inserter, FocusToken, capture_focus, foreground_still, Clipboard

__all__ = ["Inserter", "FocusToken", "capture_focus", "foreground_still", "Clipboard"]
