"""Append-only, hash-chained ledger stored in SQLite.

Each entry stores the SHA-256 hash of the previous entry, so editing or
deleting any row breaks the chain and is caught by verify.py.

The hash of an entry is SHA-256 over the canonical JSON of
``{seq, timestamp, session_id, agent, action, payload}`` (sorted keys, no
whitespace) followed by ``prev_hash``.

Red flags produced by the detector live in a second table of the same
database. They are *not* part of the chain: they are derived data and can be
recomputed from the code at any time.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

LogEntry = dict[str, Any]
RedFlag = dict[str, Any]

GENESIS_HASH = "0" * 64

ACTIONS = (
    "session_start",
    "tool_call",
    "file_edit",
    "file_delete",
    "command",
    "checkpoint",
    "session_end",
)

# Fields covered by the hash (prev_hash is mixed in separately).
HASHED_FIELDS = ("seq", "timestamp", "session_id", "agent", "action", "payload")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    seq        INTEGER PRIMARY KEY,
    timestamp  TEXT NOT NULL,
    session_id TEXT NOT NULL,
    agent      TEXT NOT NULL,
    action     TEXT NOT NULL,
    payload    TEXT NOT NULL,
    prev_hash  TEXT NOT NULL,
    hash       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_session ON entries(session_id);
CREATE TABLE IF NOT EXISTS red_flags (
    pk         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    flag       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_flags_session ON red_flags(session_id);
"""


def canonical_json(obj: Any) -> str:
    """Deterministic JSON: sorted keys, no whitespace, non-ASCII kept as is."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def utc_now() -> str:
    """Current UTC time as ISO 8601 with a trailing Z."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _row_to_entry(row: sqlite3.Row) -> LogEntry:
    entry = {key: row[key] for key in row.keys()}
    entry["payload"] = json.loads(entry["payload"])
    return entry


def write_anchor(anchor_path: str | Path, seq: int, hash_: str) -> None:
    """Atomically write the latest (seq, hash) to a file kept outside the agent's reach."""
    anchor_path = Path(anchor_path)
    anchor_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=anchor_path.parent, prefix=".anchor-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"seq": seq, "hash": hash_}, fh)
        os.replace(tmp, anchor_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read_anchor(anchor_path: str | Path) -> dict[str, Any]:
    """Read an anchor file written by write_anchor."""
    return json.loads(Path(anchor_path).read_text(encoding="utf-8"))


class Ledger:
    """SQLite-backed, hash-chained log of agent actions."""

    def __init__(
        self,
        db_path: str | Path,
        anchor_path: str | Path | None = None,
        readonly: bool = False,
    ) -> None:
        """Open (and, unless readonly, create) the database.

        Args:
            db_path: SQLite file.
            anchor_path: if given, the newest (seq, hash) is written there
                after every append so truncation of the log can be detected.
            readonly: open an existing database without ability to write.
                Raises FileNotFoundError if it does not exist.
        """
        self.db_path = Path(db_path)
        self.anchor_path = Path(anchor_path) if anchor_path else None
        self.readonly = readonly
        self.conn: sqlite3.Connection | None = None

        if readonly:
            if not self.db_path.is_file():
                raise FileNotFoundError(f"ledger not found: {self.db_path}")
            uri = self.db_path.resolve().as_uri() + "?mode=ro"
            self.conn = sqlite3.connect(uri, uri=True, timeout=30, isolation_level=None)
        else:
            if self.db_path.parent and not self.db_path.parent.exists():
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        if not readonly:
            self._init_schema()

    # -- lifecycle ---------------------------------------------------------

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the database connection."""
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def _db(self) -> sqlite3.Connection:
        if self.conn is None:
            raise RuntimeError("ledger is closed")
        return self.conn

    def _init_schema(self) -> None:
        """Create the entries and red_flags tables if they do not exist."""
        self._db().executescript(_SCHEMA)

    # -- hashing -----------------------------------------------------------

    @staticmethod
    def compute_hash(entry: LogEntry, prev_hash: str) -> str:
        """Return the SHA-256 hex digest of the entry chained to prev_hash.

        Only the fields in HASHED_FIELDS are used, so the entry may or may
        not already carry ``hash`` / ``prev_hash`` keys.
        """
        body = {key: entry[key] for key in HASHED_FIELDS}
        return hashlib.sha256((canonical_json(body) + prev_hash).encode("utf-8")).hexdigest()

    # -- writing -----------------------------------------------------------

    def append(self, entry: LogEntry) -> LogEntry:
        """Append an entry, filling in seq, prev_hash and hash; return the stored entry.

        Required keys: session_id, agent, action, payload. ``timestamp`` is
        filled in when missing. The read of the chain tip and the insert run
        in one IMMEDIATE transaction, so concurrent writers (several hook
        processes) cannot fork the chain.
        """
        if self.readonly:
            raise PermissionError("ledger was opened read-only")
        missing = [k for k in ("session_id", "agent", "action", "payload") if k not in entry]
        if missing:
            raise ValueError(f"log entry is missing: {', '.join(missing)}")
        if entry["action"] not in ACTIONS:
            raise ValueError(f"unknown action {entry['action']!r}; expected one of {ACTIONS}")
        if not isinstance(entry["payload"], dict):
            raise ValueError("payload must be a JSON object")
        for key in ("session_id", "agent"):
            if not isinstance(entry[key], str) or not entry[key]:
                raise ValueError(f"{key} must be a non-empty string")

        payload_json = canonical_json(entry["payload"])  # raises TypeError if not JSON-able
        conn = self._db()
        conn.execute("BEGIN IMMEDIATE")
        try:
            tip = conn.execute(
                "SELECT seq, hash FROM entries ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            seq = 0 if tip is None else tip["seq"] + 1
            prev_hash = GENESIS_HASH if tip is None else tip["hash"]

            stored: LogEntry = {
                "seq": seq,
                "timestamp": entry.get("timestamp") or utc_now(),
                "session_id": entry["session_id"],
                "agent": entry["agent"],
                "action": entry["action"],
                "payload": json.loads(payload_json),
            }
            stored["prev_hash"] = prev_hash
            stored["hash"] = self.compute_hash(stored, prev_hash)

            conn.execute(
                "INSERT INTO entries (seq, timestamp, session_id, agent, action, payload, prev_hash, hash)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    seq,
                    stored["timestamp"],
                    stored["session_id"],
                    stored["agent"],
                    stored["action"],
                    payload_json,
                    prev_hash,
                    stored["hash"],
                ),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

        if self.anchor_path is not None:
            write_anchor(self.anchor_path, seq, stored["hash"])
        return stored

    # -- reading -----------------------------------------------------------

    def entries(self, session_id: str | None = None) -> Iterator[LogEntry]:
        """Yield entries in order, optionally filtered by session."""
        if session_id is None:
            rows = self._db().execute("SELECT * FROM entries ORDER BY seq").fetchall()
        else:
            rows = self._db().execute(
                "SELECT * FROM entries WHERE session_id = ? ORDER BY seq", (session_id,)
            ).fetchall()
        for row in rows:
            yield _row_to_entry(row)

    def sessions(self) -> list[dict[str, Any]]:
        """Summarise every recorded session, newest first."""
        rows = self._db().execute(
            """
            SELECT session_id,
                   MIN(agent)     AS agent,
                   MIN(timestamp) AS started_at,
                   MAX(timestamp) AS last_at,
                   COUNT(*)       AS entry_count,
                   MIN(seq)       AS first_seq
            FROM entries GROUP BY session_id ORDER BY first_seq DESC
            """
        ).fetchall()
        out = []
        for row in rows:
            info = {key: row[key] for key in row.keys() if key != "first_seq"}
            info["flag_count"] = self._db().execute(
                "SELECT COUNT(*) FROM red_flags WHERE session_id = ?", (row["session_id"],)
            ).fetchone()[0]
            out.append(info)
        return out

    # -- red flags ---------------------------------------------------------

    def add_flags(self, flags: list[RedFlag], session_id: str | None = None) -> int:
        """Store detector output for a session (or None); returns how many were stored."""
        if self.readonly:
            raise PermissionError("ledger was opened read-only")
        conn = self._db()
        conn.execute("BEGIN IMMEDIATE")
        try:
            for flag in flags:
                stored = dict(flag)
                if session_id is not None:
                    stored["session_id"] = session_id
                conn.execute(
                    "INSERT INTO red_flags (session_id, flag) VALUES (?, ?)",
                    (stored.get("session_id"), canonical_json(stored)),
                )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        return len(flags)

    def flags(self, session_id: str | None = None) -> list[RedFlag]:
        """Return stored red flags, optionally only those of one session."""
        if session_id is None:
            rows = self._db().execute("SELECT flag FROM red_flags ORDER BY pk").fetchall()
        else:
            rows = self._db().execute(
                "SELECT flag FROM red_flags WHERE session_id = ? ORDER BY pk", (session_id,)
            ).fetchall()
        return [json.loads(row["flag"]) for row in rows]
