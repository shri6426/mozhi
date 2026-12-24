"""Frozen executable entry point for MOZHI (PyInstaller)."""

from __future__ import annotations

import os
import sys

from mozhi._streams import ensure_std_streams

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
ensure_std_streams()

from mozhi.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
