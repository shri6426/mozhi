"""Retention modes: store / 24h / never enforcement, delete all, export."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Optional

from .db import connect


def _scrub(conn) -> None:
    """Flush deleted transcript pages out of the WAL after retention deletion.

    secure_delete zeroes freed pages in the main database, but in WAL mode the
    old page images can remain in the -wal file until a checkpoint. TRUNCATE
    checkpoints and resets the WAL; failures are non-fatal (e.g. another
    connection holds a read lock).
    """
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        pass


def enforce_retention(mode: str, conn=None) -> int:
    """Apply retention mode. Returns number of rows deleted."""
    close = False
    if conn is None:
        conn = connect()
        close = True
    try:
        if mode == "never":
            cur = conn.execute("DELETE FROM dictations")
            _scrub(conn)
            return cur.rowcount
        if mode == "24h":
            # created_at uses SQLite's datetime('now') format: "YYYY-MM-DD HH:MM:SS"
            # (UTC, space separator). Compare like-for-like — an ISO 'T' separator
            # makes same-day rows look older and deletes up to 48h of history.
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
            cur = conn.execute("DELETE FROM dictations WHERE created_at < ?", (cutoff,))
            if cur.rowcount:
                _scrub(conn)
            return cur.rowcount
        # "store" -> keep everything
        return 0
    finally:
        if close:
            conn.close()


def save_with_retention(
    conn,
    repo,
    mode: str,
    raw: str,
    final: str,
    method: str,
    latency_ms: Optional[int] = None,
    audio_s: Optional[float] = None,
    status: str = "inserted",
) -> Optional[int]:
    """Persist one dictation according to the retention policy.

    * ``never``: never writes transcript text to SQLite (not even briefly);
      still purges any rows left over from an earlier retention setting.
    * ``24h``: saves, then deletes rows older than 24 hours.
    * ``store``: saves and keeps.

    Returns the new row id, or None when nothing was stored.
    """
    if mode == "never":
        enforce_retention("never", conn)
        return None
    row_id = repo.save(raw, final, method, latency_ms, audio_s, status)
    if mode == "24h":
        enforce_retention("24h", conn)
    return int(row_id)


def delete_all(conn=None) -> int:
    close = False
    if conn is None:
        conn = connect()
        close = True
    try:
        cur = conn.execute("DELETE FROM dictations")
        _scrub(conn)
        return cur.rowcount
    finally:
        if close:
            conn.close()


__all__ = ["enforce_retention", "save_with_retention", "delete_all"]
