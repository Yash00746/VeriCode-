"""Integrity verification for the ledger.

Owner: person B.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class VerifyResult:
    """Outcome of a ledger integrity check."""

    ok: bool
    entries_checked: int = 0
    errors: list[str] = field(default_factory=list)


def verify_ledger(db_path: str | Path) -> VerifyResult:
    """Walk the hash chain and report broken links or edited entries.

    TODO(B): recompute each hash with Ledger.compute_hash and compare;
    check that seq numbers have no gaps.
    """
    raise NotImplementedError
