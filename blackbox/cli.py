"""Command-line entry point for Black Box.

Usage:
    blackbox check  BEFORE AFTER         Compare two versions of code and report red flags.
    blackbox verify [--db PATH]          Verify the integrity of the recorded ledger.
    blackbox serve  [--host H --port P]  Start the API server for the dashboard.
"""

from __future__ import annotations

import argparse
import sys

from blackbox import __version__

DEFAULT_DB = "blackbox.db"


def cmd_check(args: argparse.Namespace) -> int:
    """Run the detector on a before/after pair and print red flags.

    TODO(A): call blackbox.detector.compare.compare_paths and print results
    as text or JSON (--json). Exit non-zero when red flags are found.
    """
    print(f"[placeholder] check: {args.before} -> {args.after}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Verify that the ledger has not been tampered with.

    TODO(B): call blackbox.recorder.verify.verify_ledger and report the result.
    """
    print(f"[placeholder] verify: {args.db}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    """Start the Flask API.

    TODO(B): build the app with blackbox.api.app.create_app and run it.
    """
    print(f"[placeholder] serve: http://{args.host}:{args.port}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="blackbox",
        description="Record what AI coding agents do and catch cheating.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="detect red flags between two code versions")
    p_check.add_argument("before", help="path to the original file or directory")
    p_check.add_argument("after", help="path to the changed file or directory")
    p_check.add_argument("--json", action="store_true", help="output red flags as JSON")
    p_check.set_defaults(func=cmd_check)

    p_verify = sub.add_parser("verify", help="verify ledger integrity")
    p_verify.add_argument("--db", default=DEFAULT_DB, help="path to the SQLite ledger")
    p_verify.set_defaults(func=cmd_verify)

    p_serve = sub.add_parser("serve", help="start the dashboard API")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=5000)
    p_serve.add_argument("--db", default=DEFAULT_DB, help="path to the SQLite ledger")
    p_serve.set_defaults(func=cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch to the chosen subcommand."""
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
