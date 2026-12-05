"""Append-only, hash-chained ledger stored in SQLite.

Each entry stores the SHA-256 hash of the previous entry, so editing or
deleting any row breaks the chain and is caught by verify.py.

Owner: person B.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Iterator

LogEntry = dict[str, Any]

GENESIS_HASH = "0" * 64


class Ledger:
    """SQLite-backed, hash-chained log of agent actions."""

    def __init__(self, db_path: str | Path) -> None:
        """Remember the database path.

        TODO(B): open the connection and call self._init_schema().
        """
        self.db_path = Path(db_path)
        self.conn: sqlite3.Connection | None = None

    def _init_schema(self) -> None:
        """Create the entries table if it does not exist.

        TODO(B): columns seq, timestamp, session_id, agent, action,
        payload (JSON text), prev_hash, hash.
        """
        raise NotImplementedError

    @staticmethod
    def compute_hash(entry: LogEntry, prev_hash: str) -> str:
        """Return the SHA-256 hex digest of the entry chained to prev_hash.

        TODO(B): hash canonical JSON (sorted keys, no whitespace) + prev_hash.
        """
        raise NotImplementedError

    def append(self, entry: LogEntry) -> LogEntry:
        """Append an entry, filling in seq, prev_hash and hash; return the stored entry.

        TODO(B): implement.
        """
        raise NotImplementedError

    def entries(self, session_id: str | None = None) -> Iterator[LogEntry]:
        """Yield entries in order, optionally filtered by session.

        TODO(B): implement.
        """
        raise NotImplementedError

    def close(self) -> None:
        """Close the database connection."""
        if self.conn is not None:
            self.conn.close()
            self.conn = None
