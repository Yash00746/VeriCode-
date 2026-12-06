"""Take and export git snapshots so the detector can compare before/after.

Snapshots never disturb the user's branch or staging area. A snapshot is a
parentless commit built from a *temporary* index (``GIT_INDEX_FILE``), so
HEAD, the real index and the working tree are left alone. Each commit is
kept alive by a ref under ``refs/blackbox/snapshots/``. Files ignored by
``.gitignore`` are not captured.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SNAPSHOT_REF_PREFIX = "refs/blackbox/snapshots/"

_AUTHOR_ENV = {
    "GIT_AUTHOR_NAME": "Black Box",
    "GIT_AUTHOR_EMAIL": "blackbox@localhost",
    "GIT_COMMITTER_NAME": "Black Box",
    "GIT_COMMITTER_EMAIL": "blackbox@localhost",
}

_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")


class SnapshotError(RuntimeError):
    """A git command failed."""


def _git(repo: Path, *args: str, env: dict[str, str] | None = None, text: bool = True):
    full_env = {**os.environ, **(env or {})}
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=full_env,
        capture_output=True,
        text=text,
        encoding="utf-8" if text else None,
    )
    if proc.returncode != 0:
        stderr = proc.stderr if text else proc.stderr.decode("utf-8", "replace")
        raise SnapshotError(f"git {' '.join(args)} failed: {stderr.strip()}")
    return proc.stdout


def _toplevel(repo: Path) -> Path:
    return Path(_git(Path(repo), "rev-parse", "--show-toplevel").strip())


def take_snapshot(repo: Path, label: str) -> str:
    """Snapshot the current working tree and return its commit SHA.

    Includes tracked and untracked (non-ignored) files exactly as they are on
    disk right now, including uncommitted edits. Does not change HEAD, the
    index, the stash or any branch.
    """
    root = _toplevel(Path(repo))
    with tempfile.TemporaryDirectory(prefix="blackbox-index-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(root, "add", "--all", "--", ".", env=env)
        tree = _git(root, "write-tree", env=env).strip()

    message = label.strip() or "snapshot"
    sha = _git(root, "commit-tree", tree, "-m", message, env=_AUTHOR_ENV).strip()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    _git(root, "update-ref", f"{SNAPSHOT_REF_PREFIX}{stamp}-{sha[:8]}", sha)
    return sha


def export_snapshot(repo: Path, sha: str, dest: Path) -> Path:
    """Write the files of a snapshot into `dest` for the detector to read."""
    if not _SHA_RE.match(sha):
        raise ValueError(f"not a commit SHA: {sha!r}")
    root = _toplevel(Path(repo))
    archive = _git(root, "archive", "--format=zip", sha, text=False)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        zf.extractall(dest)  # zipfile strips absolute paths and ".." components
    return dest


def list_snapshots(repo: Path) -> list[dict[str, str]]:
    """Return known snapshots as [{"sha": ..., "label": ..., "created_at": ...}], oldest first."""
    root = _toplevel(Path(repo))
    out = _git(
        root,
        "for-each-ref",
        "--sort=refname",
        "--format=%(objectname)%09%(creatordate:iso-strict)%09%(subject)",
        SNAPSHOT_REF_PREFIX,
    )
    snapshots = []
    for line in out.splitlines():
        sha, created_at, label = line.split("\t", 2)
        snapshots.append({"sha": sha, "label": label, "created_at": created_at})
    return snapshots
