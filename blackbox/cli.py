"""Command-line entry point for Black Box.

Usage:
    blackbox check  BEFORE AFTER         Compare two versions of code and report red flags.
    blackbox verify [--db PATH]          Verify the integrity of the recorded ledger.
    blackbox serve  [--host H --port P]  Start the API server for the dashboard.
    blackbox record ...                  Append one event to the ledger (for agent hooks).
    blackbox snapshot take|list|export   Git snapshots of the working tree.

Exit codes: 0 = clean, 1 = red flags found / ledger failed verification,
2 = bad input or runtime error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from blackbox import __version__

DEFAULT_DB = "blackbox.db"


def _err(message: str) -> int:
    print(f"blackbox: {message}", file=sys.stderr)
    return 2


def format_flag(flag: dict) -> str:
    """One red flag as human-readable text."""
    where = flag["file"] + (f":{flag['line']}" if flag.get("line") else "")
    symbol = f" ({flag['symbol']})" if flag.get("symbol") else ""
    return f"[{flag['severity'].upper():6}] {where}  {flag['rule']}{symbol}\n         {flag['message']}"


def cmd_check(args: argparse.Namespace) -> int:
    """Run the detector on a before/after pair and print red flags."""
    from blackbox.detector.compare import compare_paths

    try:
        flags = compare_paths(Path(args.before), Path(args.after))
    except (FileNotFoundError, ValueError) as exc:
        return _err(str(exc))

    if args.session:
        from blackbox.recorder.ledger import Ledger

        with Ledger(args.db, anchor_path=args.anchor) as ledger:
            ledger.add_flags(flags, session_id=args.session)

    if args.json:
        print(json.dumps(flags, indent=2))
    elif flags:
        for flag in flags:
            print(format_flag(flag))
        print(f"\n{len(flags)} red flag(s) found.")
    else:
        print("No red flags found.")
    return 1 if flags else 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Verify that the ledger has not been tampered with."""
    from blackbox.recorder.verify import verify_ledger

    result = verify_ledger(args.db, args.anchor)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    elif result.ok:
        print(f"OK: {result.entries_checked} entries verified, chain intact.")
    else:
        print(f"FAILED after checking {result.entries_checked} entries:")
        for error in result.errors:
            print(f"  - {error}")
    return 0 if result.ok else 1


def cmd_serve(args: argparse.Namespace) -> int:
    """Start the Flask API."""
    from blackbox.api.app import create_app

    app = create_app(args.db, args.anchor)
    print(f"Serving {args.db} on http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port)
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    """Append one event to the ledger."""
    from blackbox.recorder.hooks import record_event
    from blackbox.recorder.ledger import Ledger

    raw = sys.stdin.read() if args.payload == "-" else args.payload
    try:
        payload = json.loads(raw)
        with Ledger(args.db, anchor_path=args.anchor) as ledger:
            entry = record_event(args.session, args.agent, args.action, payload, ledger)
    except (ValueError, TypeError) as exc:  # includes json.JSONDecodeError
        return _err(str(exc))
    print(json.dumps(entry))
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    """Take, list or export git snapshots."""
    from blackbox.checkpoints import git_snapshots as gs

    repo = Path(args.repo)
    try:
        if args.snapshot_command == "take":
            sha = gs.take_snapshot(repo, args.label)
            if args.session:
                from blackbox.recorder.hooks import on_checkpoint
                from blackbox.recorder.ledger import Ledger

                with Ledger(args.db, anchor_path=args.anchor) as ledger:
                    on_checkpoint(args.session, args.agent, sha, args.label, ledger)
            print(sha)
        elif args.snapshot_command == "list":
            for snap in gs.list_snapshots(repo):
                print(f"{snap['sha'][:12]}  {snap['created_at']}  {snap['label']}")
        else:
            print(gs.export_snapshot(repo, args.sha, Path(args.dest)))
    except (gs.SnapshotError, ValueError, OSError) as exc:
        return _err(str(exc))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser with all subcommands."""
    from blackbox.recorder.ledger import ACTIONS

    parser = argparse.ArgumentParser(
        prog="blackbox",
        description="Record what AI coding agents do and catch cheating.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_db(p: argparse.ArgumentParser) -> None:
        p.add_argument("--db", default=DEFAULT_DB, help="path to the SQLite ledger")
        p.add_argument("--anchor", default=None, help="file holding the latest ledger hash (detects truncation)")

    p_check = sub.add_parser("check", help="detect red flags between two code versions")
    p_check.add_argument("before", help="path to the original file or directory")
    p_check.add_argument("after", help="path to the changed file or directory")
    p_check.add_argument("--json", action="store_true", help="output red flags as JSON")
    p_check.add_argument("--session", help="store the red flags in the ledger under this session id")
    add_db(p_check)
    p_check.set_defaults(func=cmd_check)

    p_verify = sub.add_parser("verify", help="verify ledger integrity")
    p_verify.add_argument("--json", action="store_true", help="output the result as JSON")
    add_db(p_verify)
    p_verify.set_defaults(func=cmd_verify)

    p_serve = sub.add_parser("serve", help="start the dashboard API")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=5000)
    add_db(p_serve)
    p_serve.set_defaults(func=cmd_serve)

    p_record = sub.add_parser("record", help="append one event to the ledger")
    p_record.add_argument("--session", required=True, help="session id")
    p_record.add_argument("--agent", required=True, help="agent name, e.g. claude-code")
    p_record.add_argument("--action", required=True, choices=ACTIONS)
    p_record.add_argument("--payload", default="{}", help="JSON object, or - to read it from stdin")
    add_db(p_record)
    p_record.set_defaults(func=cmd_record)

    p_snap = sub.add_parser("snapshot", help="git snapshots of the working tree")
    p_snap.add_argument("--repo", default=".", help="path inside the git repository")
    snap_sub = p_snap.add_subparsers(dest="snapshot_command", required=True)
    p_take = snap_sub.add_parser("take", help="snapshot the working tree, print the commit SHA")
    p_take.add_argument("label")
    p_take.add_argument("--session", help="also record a checkpoint entry for this session")
    p_take.add_argument("--agent", default="blackbox", help="agent name for the checkpoint entry")
    add_db(p_take)
    snap_sub.add_parser("list", help="list snapshots")
    p_export = snap_sub.add_parser("export", help="write a snapshot's files to a directory")
    p_export.add_argument("sha")
    p_export.add_argument("dest")
    p_snap.set_defaults(func=cmd_snapshot)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch to the chosen subcommand."""
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
