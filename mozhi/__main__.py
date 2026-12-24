"""MOZHI entry point: `python -m mozhi`."""

from __future__ import annotations

import os

from ._streams import ensure_std_streams

# Privacy / quiet console: no Hugging Face telemetry, no symlink warnings on
# Windows without Developer Mode (models are cached as regular files).
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
ensure_std_streams()

from .app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
