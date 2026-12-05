"""Hooks that receive events from AI coding agents.

An agent (or its harness) calls these hooks when it runs a tool, edits a
file or runs a command. Each event becomes a log entry matching
schemas/log_entry.json and is appended to the ledger.

Owner: person B.
"""

from __future__ import annotations

from typing import Any

LogEntry = dict[str, Any]


def build_entry(session_id: str, agent: str, action: str, payload: dict[str, Any]) -> LogEntry:
    """Create a log entry dict without hash fields (the ledger fills those in).

    TODO(B): add a UTC timestamp and validate against schemas/log_entry.json.
    """
    raise NotImplementedError


def on_tool_call(session_id: str, agent: str, tool: str, args: dict[str, Any]) -> None:
    """Record that the agent called a tool.

    TODO(B): build_entry(...) then Ledger.append(...).
    """
    raise NotImplementedError


def on_file_edit(session_id: str, agent: str, path: str, diff: str) -> None:
    """Record a file edit, including the diff.

    TODO(B): implement.
    """
    raise NotImplementedError


def on_command(session_id: str, agent: str, command: str, exit_code: int) -> None:
    """Record a shell command and its exit code.

    TODO(B): implement.
    """
    raise NotImplementedError
