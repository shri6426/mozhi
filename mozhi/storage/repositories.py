"""Repositories: dictations, dictionary, snippets, settings, usage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
import sqlite3

from .db import connect


@dataclass
class DictationRecord:
    id: int
    raw_text: str
    final_text: str
    method: str
    latency_ms: Optional[int]
    audio_s: Optional[float]
    created_at: str
    status: str


class DictationRepository:
    def __init__(self, conn: sqlite3.Connection | None = None) -> None:
        self._conn = connect() if conn is None else conn

    def save(self, raw: str, final: str, method: str,
             latency_ms: Optional[int] = None,
             audio_s: Optional[float] = None,
             status: str = "inserted") -> int:
        cur = self._conn.execute(
            "INSERT INTO dictations (raw_text, final_text, method, latency_ms, audio_s, status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (raw, final, method, latency_ms, audio_s, status),
        )
        return int(cur.lastrowid)

    def list(self, limit: int = 100, offset: int = 0) -> list[DictationRecord]:
        rows = self._conn.execute(
            "SELECT id, raw_text, final_text, method, latency_ms, audio_s, created_at, status "
            "FROM dictations ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [DictationRecord(**dict(r)) for r in rows]

    def search(self, query: str = "", limit: int = 200) -> list[DictationRecord]:
        q = (query or "").strip()
        if not q:
            return self.list(limit=limit)
        # Treat % and _ as literal search characters, not SQL wildcards.
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        rows = self._conn.execute(
            "SELECT id, raw_text, final_text, method, latency_ms, audio_s, created_at, status "
            "FROM dictations "
            "WHERE final_text LIKE ? ESCAPE '\\' OR raw_text LIKE ? ESCAPE '\\' "
            "OR method LIKE ? ESCAPE '\\' "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (like, like, like, limit),
        ).fetchall()
        return [DictationRecord(**dict(r)) for r in rows]

    def stats(self) -> dict:
        row = self._conn.execute(
            "SELECT COUNT(*) AS cnt, AVG(latency_ms) AS avg_lat, SUM(audio_s) AS total_s "
            "FROM dictations"
        ).fetchone()
        words_rows = self._conn.execute("SELECT final_text FROM dictations").fetchall()
        total_words = sum(len((r["final_text"] or "").split()) for r in words_rows)
        return {
            "count": int(row["cnt"] or 0),
            "avg_latency_ms": int(round(row["avg_lat"])) if row["avg_lat"] is not None else 0,
            "total_audio_s": float(row["total_s"] or 0.0),
            "total_words": total_words,
        }

    def get(self, dictation_id: int) -> Optional[DictationRecord]:
        row = self._conn.execute(
            "SELECT id, raw_text, final_text, method, latency_ms, audio_s, created_at, status "
            "FROM dictations WHERE id=?", (dictation_id,)
        ).fetchone()
        return DictationRecord(**dict(row)) if row else None

    def delete(self, dictation_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM dictations WHERE id=?", (dictation_id,))
        return cur.rowcount > 0

    def delete_all(self) -> int:
        cur = self._conn.execute("DELETE FROM dictations")
        return cur.rowcount

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS c FROM dictations").fetchone()
        return int(row["c"])


@dataclass
class DictionaryEntry:
    id: int
    word: str
    replacement: Optional[str]
    added_at: str


class DictionaryRepository:
    def __init__(self, conn: sqlite3.Connection | None = None) -> None:
        self._conn = connect() if conn is None else conn

    def list(self) -> list[DictionaryEntry]:
        rows = self._conn.execute(
            "SELECT id, word, replacement, added_at FROM dictionary ORDER BY word"
        ).fetchall()
        return [DictionaryEntry(**dict(r)) for r in rows]

    def add(self, word: str, replacement: Optional[str] = None) -> int:
        word = word.strip()
        self._conn.execute(
            "INSERT INTO dictionary (word, replacement) VALUES (?, ?) "
            "ON CONFLICT(word) DO UPDATE SET replacement=excluded.replacement",
            (word, replacement.strip() if isinstance(replacement, str) and replacement.strip() else None),
        )
        row = self._conn.execute(
            "SELECT id FROM dictionary WHERE word=?", (word,)
        ).fetchone()
        return int(row["id"])

    def remove(self, word: str) -> bool:
        cur = self._conn.execute("DELETE FROM dictionary WHERE word=?", (word,))
        return cur.rowcount > 0

    def lookup(self, word: str) -> Optional[DictionaryEntry]:
        row = self._conn.execute(
            "SELECT id, word, replacement, added_at FROM dictionary WHERE word=?", (word,)
        ).fetchone()
        return DictionaryEntry(**dict(row)) if row else None

    def all_map(self) -> dict[str, Optional[str]]:
        rows = self._conn.execute("SELECT word, replacement FROM dictionary").fetchall()
        return {r["word"]: r["replacement"] for r in rows}


@dataclass
class Snippet:
    id: int
    trigger: str
    body: str
    created_at: str


class SnippetRepository:
    def __init__(self, conn: sqlite3.Connection | None = None) -> None:
        self._conn = connect() if conn is None else conn

    def list(self) -> list[Snippet]:
        rows = self._conn.execute(
            "SELECT id, trigger, body, created_at FROM snippets ORDER BY trigger"
        ).fetchall()
        return [Snippet(**dict(r)) for r in rows]

    def add(self, trigger: str, body: str) -> int:
        trigger = trigger.strip()
        self._conn.execute(
            "INSERT INTO snippets (trigger, body) VALUES (?, ?) "
            "ON CONFLICT(trigger) DO UPDATE SET body=excluded.body",
            (trigger, body),
        )
        row = self._conn.execute(
            "SELECT id FROM snippets WHERE trigger=?", (trigger,)
        ).fetchone()
        return int(row["id"])

    def remove(self, trigger: str) -> bool:
        cur = self._conn.execute("DELETE FROM snippets WHERE trigger=?", (trigger,))
        return cur.rowcount > 0


class SettingsRepository:
    def __init__(self, conn: sqlite3.Connection | None = None) -> None:
        self._conn = connect() if conn is None else conn

    def get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self._conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def delete(self, key: str) -> bool:
        cur = self._conn.execute("DELETE FROM settings WHERE key=?", (key,))
        return cur.rowcount > 0

    def all(self) -> dict[str, str]:
        rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}


__all__ = [
    "DictationRecord", "DictationRepository",
    "DictionaryEntry", "DictionaryRepository",
    "Snippet", "SnippetRepository",
    "SettingsRepository",
]
