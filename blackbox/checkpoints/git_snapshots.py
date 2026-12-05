"""Take and export git snapshots so the detector can compare before/after.

Snapshots must not disturb the user's branch or staging area (for example,
use `git stash create` or a separate ref namespace such as refs/blackbox/).
"""

from __future__ import annotations

from pathlib import Path


def take_snapshot(repo: Path, label: str) -> str:
    """Snapshot the current working tree and return its commit SHA.

    TODO: implement without changing HEAD or the index.
    """
    raise NotImplementedError


def export_snapshot(repo: Path, sha: str, dest: Path) -> Path:
    """Write the files of a snapshot into `dest` for the detector to read.

    TODO: implement (e.g. with `git archive`).
    """
    raise NotImplementedError


def list_snapshots(repo: Path) -> list[dict[str, str]]:
    """Return known snapshots as [{"sha": ..., "label": ..., "created_at": ...}].

    TODO: implement.
    """
    raise NotImplementedError
