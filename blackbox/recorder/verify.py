"""Integrity verification for the ledger.

Checks, in order, for every row:

* ``seq`` runs 0, 1, 2, ... with no gaps (catches deleted rows),
* ``prev_hash`` equals the stored hash of the row before (catches reordering),
* ``hash`` equals the recomputed hash (catches edited rows).

If an anchor file is supplied it also catches truncation of the log tail,
which the chain alone cannot see.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from blackbox.recorder.ledger import GENESIS_HASH, Ledger, read_anchor


@dataclass
class VerifyResult:
    """Outcome of a ledger integrity check."""

    ok: bool
    entries_checked: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "entries_checked": self.entries_checked, "errors": list(self.errors)}


def verify_ledger(db_path: str | Path, anchor_path: str | Path | None = None) -> VerifyResult:
    """Walk the hash chain and report broken links or edited entries.

    A missing database file is a failure, not an empty ledger: an agent that
    deletes the log must not pass verification.
    """
    result = VerifyResult(ok=False)
    db_path = Path(db_path)
    if not db_path.is_file():
        result.errors.append(f"ledger not found: {db_path}")
        return result

    try:
        ledger = Ledger(db_path, readonly=True)
    except (sqlite3.Error, OSError) as exc:
        result.errors.append(f"cannot open ledger: {exc}")
        return result

    with ledger:
        try:
            rows = ledger._db().execute("SELECT * FROM entries ORDER BY seq").fetchall()
        except sqlite3.DatabaseError as exc:
            result.errors.append(f"not a valid ledger: {exc}")
            return result

        expected_seq = 0
        prev_hash = GENESIS_HASH
        by_seq: dict[int, str] = {}
        for row in rows:
            result.entries_checked += 1
            seq = row["seq"]
            if seq != expected_seq:
                result.errors.append(
                    f"seq gap: expected {expected_seq} but found {seq} (rows missing or reordered)"
                )
            if row["prev_hash"] != prev_hash:
                result.errors.append(
                    f"entry {seq}: prev_hash does not match the previous entry's hash"
                )
            try:
                entry = {
                    "seq": seq,
                    "timestamp": row["timestamp"],
                    "session_id": row["session_id"],
                    "agent": row["agent"],
                    "action": row["action"],
                    "payload": json.loads(row["payload"]),
                }
                recomputed = Ledger.compute_hash(entry, row["prev_hash"])
            except (ValueError, TypeError) as exc:
                result.errors.append(f"entry {seq}: payload is not valid JSON ({exc})")
            else:
                if recomputed != row["hash"]:
                    result.errors.append(f"entry {seq}: hash mismatch (row was modified)")
            by_seq[seq] = row["hash"]
            prev_hash = row["hash"]
            expected_seq = seq + 1

    if anchor_path is not None:
        _check_anchor(Path(anchor_path), by_seq, result)

    result.ok = not result.errors
    return result


def _check_anchor(anchor_path: Path, by_seq: dict[int, str], result: VerifyResult) -> None:
    if not anchor_path.is_file():
        result.errors.append(f"anchor file not found: {anchor_path}")
        return
    try:
        anchor = read_anchor(anchor_path)
        anchor_seq, anchor_hash = int(anchor["seq"]), str(anchor["hash"])
    except (ValueError, KeyError, TypeError) as exc:
        result.errors.append(f"anchor file is unreadable: {exc}")
        return

    if not by_seq or max(by_seq) < anchor_seq:
        last = max(by_seq) if by_seq else None
        result.errors.append(
            f"ledger truncated: anchor says entry {anchor_seq} exists but the last entry is {last}"
        )
    elif by_seq.get(anchor_seq) != anchor_hash:
        result.errors.append(f"entry {anchor_seq} does not match the anchored hash")
