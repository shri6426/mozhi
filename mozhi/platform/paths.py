"""Cross-platform application directory paths.

All MOZHI user data lives under %LOCALAPPDATA%\\MOZHI on Windows
(or XDG/data home elsewhere). If a legacy %LOCALAPPDATA%\\MARCA directory
exists from before the rename, it is migrated once cleanly so downloaded
models, settings, dictionary entries, and history are preserved.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _env(name: str, fallback: str) -> str:
    return os.environ.get(name) or fallback


def _base_root() -> Path:
    if sys.platform == "win32":
        return Path(_env("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    if sys.platform == "darwin":
        return Path(_env("XDG_DATA_HOME", str(Path.home() / "Library" / "Application Support")))
    return Path(_env("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))


def _migrate_legacy_dir(target: Path, legacy: Path) -> Path:
    """Safely migrate legacy MARCA folder -> MOZHI when unlocked."""
    if not target.exists() and legacy.exists():
        try:
            legacy.rename(target)
        except OSError:
            # Legacy app instance may still hold a handle; keep using legacy
            # until the user closes it so models/history are never lost.
            return legacy
    return target


def _rename_db(old_db: Path, new_db: Path) -> bool:
    """Rename a SQLite database together with its -wal/-shm/-journal sidecars.

    Moving only the main file orphans a pending write-ahead log, which can
    silently lose the most recent settings/history.
    """
    try:
        old_db.rename(new_db)
    except OSError:
        return False
    for suffix in ("-wal", "-shm", "-journal"):
        src = old_db.with_name(old_db.name + suffix)
        dst = new_db.with_name(new_db.name + suffix)
        if src.exists() and not dst.exists():
            try:
                src.rename(dst)
            except OSError:
                pass
    return True


def app_dir() -> Path:
    """Root application data directory."""
    root = _base_root()
    return _migrate_legacy_dir(root / "MOZHI", root / "MARCA")


def models_dir() -> Path:
    d = app_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def data_dir() -> Path:
    d = app_dir() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    d = app_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    # Keep the existing diagnostic history under the new names.
    for old_name, new_name in (("marca.log", "mozhi.log"),
                               ("marca.old.log", "mozhi.old.log")):
        old = d / old_name
        new = d / new_name
        if old.exists() and not new.exists():
            try:
                old.rename(new)
            except OSError:
                pass
    return d


def db_path() -> Path:
    d = data_dir()
    new_db = d / "mozhi.sqlite"
    old_db = d / "marca.sqlite"
    if not new_db.exists() and old_db.exists():
        if not _rename_db(old_db, new_db):
            return old_db
    return new_db


def cache_dir() -> Path:
    d = app_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def audio_tmp_dir() -> Path:
    d = cache_dir() / "audio"
    d.mkdir(parents=True, exist_ok=True)
    return d


__all__ = [
    "app_dir",
    "models_dir",
    "data_dir",
    "logs_dir",
    "db_path",
    "cache_dir",
    "audio_tmp_dir",
]
