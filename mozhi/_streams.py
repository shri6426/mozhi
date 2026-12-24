"""Safe standard streams for windowed/packaged launches.

PyInstaller windowed builds have no console, so sys.stdout and sys.stderr can be
None. Redirect them to os.devnull so diagnostic prints in background threads
can never raise AttributeError and crash a hook or transcription thread.
"""

from __future__ import annotations

import os
import sys


def ensure_std_streams() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


__all__ = ["ensure_std_streams"]
