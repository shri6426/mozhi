"""SQLite connection, pragmas, and migrations.

WAL mode, busy timeout, parameterized SQL, secure_delete=ON.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ..platform.paths import db_path


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA busy_timeout=5000;
PRAGMA secure_delete=ON;

CREATE TABLE IF NOT EXISTS dictations (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_text      TEXT NOT NULL,
    final_text    TEXT NOT NULL,
    method        TEXT NOT NULL DEFAULT 'rules',
    latency_ms    INTEGER,
    audio_s       REAL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    status        TEXT NOT NULL DEFAULT 'inserted'
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dictionary (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    word      TEXT NOT NULL UNIQUE,
    replacement TEXT,
    added_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS snippets (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger TEXT NOT NULL UNIQUE,
    body    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_dictations_created ON dictations(created_at);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


__all__ = ["connect", "SCHEMA", "db_path"]
