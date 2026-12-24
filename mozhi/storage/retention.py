"""Retention modes: store / 24h / never enforcement, delete all, export."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Optional

from .db import connect


def enforce_retention(mode: str, conn=None) -> int:
    """Apply retention mode. Returns number of rows deleted."""
    close = False
    if conn is None:
        conn = connect()
        close = True
    try:
        if mode == "never":
            cur = conn.execute("DELETE FROM dictations")
            return cur.rowcount
        if mode == "24h":
            # created_at uses SQLite's datetime('now') format: "YYYY-MM-DD HH:MM:SS"
            # (UTC, space separator). Compare like-for-like — an ISO 'T' separator
            # makes same-day rows look older and deletes up to 48h of history.
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
            cur = conn.execute("DELETE FROM dictations WHERE created_at < ?", (cutoff,))
            return cur.rowcount
        # "store" -> keep everything
        return 0
    finally:
        if close:
            conn.close()


def delete_all(conn=None) -> int:
    close = False
    if conn is None:
        conn = connect()
        close = True
    try:
        cur = conn.execute("DELETE FROM dictations")
        return cur.rowcount
    finally:
        if close:
            conn.close()


__all__ = ["enforce_retention", "delete_all"]
