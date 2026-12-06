"""Hooks that receive events from AI coding agents.

An agent (or its harness) calls these hooks when it runs a tool, edits a
file or runs a command. Each event becomes a log entry matching
schemas/log_entry.json and is appended to the ledger.

Hooks need a ledger. Pass one explicitly with ``ledger=...``, or let the hook
open the database named by the ``BLACKBOX_DB`` environment variable (default
``blackbox.db``) and the anchor file named by ``BLACKBOX_ANCHOR`` (optional).
Non-Python harnesses can use the ``blackbox record`` CLI command instead,
which calls ``record_event`` below.
"""

from __future__ import annotations

import os
from typing import Any

from blackbox.recorder.ledger import ACTIONS, Ledger, utc_now

LogEntry = dict[str, Any]

DEFAULT_DB = "blackbox.db"


def build_entry(session_id: str, agent: str, action: str, payload: dict[str, Any]) -> LogEntry:
    """Create a log entry dict without hash fields (the ledger fills those in).

    Adds a UTC timestamp and checks the fields against schemas/log_entry.json
    (seq, prev_hash and hash are assigned by the ledger, so they are not
    checked here). Raises ValueError for invalid input.
    """
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("session_id must be a non-empty string")
    if not isinstance(agent, str) or not agent:
        raise ValueError("agent must be a non-empty string")
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}; expected one of {ACTIONS}")
    if not isinstance(payload, dict):
        raise ValueError("payload must be a dict")
    return {
        "timestamp": utc_now(),
        "session_id": session_id,
        "agent": agent,
        "action": action,
        "payload": payload,
    }


def _open_default_ledger() -> Ledger:
    return Ledger(os.environ.get("BLACKBOX_DB", DEFAULT_DB), anchor_path=os.environ.get("BLACKBOX_ANCHOR"))


def record_event(
    session_id: str,
    agent: str,
    action: str,
    payload: dict[str, Any],
    ledger: Ledger | None = None,
) -> LogEntry:
    """Build an entry and append it; returns the stored entry.

    Closes the ledger afterwards only if it opened it itself.
    """
    entry = build_entry(session_id, agent, action, payload)
    if ledger is not None:
        return ledger.append(entry)
    own = _open_default_ledger()
    try:
        return own.append(entry)
    finally:
        own.close()


def on_session_start(session_id: str, agent: str, ledger: Ledger | None = None, **info: Any) -> None:
    """Record the beginning of an agent run (extra keyword args go into the payload)."""
    record_event(session_id, agent, "session_start", dict(info), ledger)


def on_session_end(session_id: str, agent: str, ledger: Ledger | None = None, **info: Any) -> None:
    """Record the end of an agent run."""
    record_event(session_id, agent, "session_end", dict(info), ledger)


def on_tool_call(
    session_id: str, agent: str, tool: str, args: dict[str, Any], ledger: Ledger | None = None
) -> None:
    """Record that the agent called a tool."""
    record_event(session_id, agent, "tool_call", {"tool": tool, "args": args}, ledger)


def on_file_edit(
    session_id: str, agent: str, path: str, diff: str, ledger: Ledger | None = None
) -> None:
    """Record a file edit, including the diff."""
    record_event(session_id, agent, "file_edit", {"path": path, "diff": diff}, ledger)


def on_file_delete(session_id: str, agent: str, path: str, ledger: Ledger | None = None) -> None:
    """Record that the agent deleted a file."""
    record_event(session_id, agent, "file_delete", {"path": path}, ledger)


def on_command(
    session_id: str, agent: str, command: str, exit_code: int, ledger: Ledger | None = None
) -> None:
    """Record a shell command and its exit code."""
    record_event(session_id, agent, "command", {"command": command, "exit_code": exit_code}, ledger)


def on_checkpoint(
    session_id: str, agent: str, sha: str, label: str, ledger: Ledger | None = None
) -> None:
    """Record that a git snapshot was taken (see blackbox.checkpoints)."""
    record_event(session_id, agent, "checkpoint", {"sha": sha, "label": label}, ledger)
