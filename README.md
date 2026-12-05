# Black Box

A flight recorder for AI coding agents.

AI coding agents are rewarded for making tests pass, and sometimes they get
there by cheating: deleting a failing test, wrapping a crash in
`except: pass`, or replacing a function body with `return True`. Black Box
does two things:

1. **Records** every action an agent takes (tool calls, file edits,
   commands) in a hash-chained SQLite ledger, so the history can't be
   quietly rewritten.
2. **Detects** cheating by comparing code before and after the agent ran
   and flagging deleted tests, skipped tests, weakened assertions,
   swallowed errors and stubbed-out functions.

A Flask API and a React dashboard show the timeline and the red flags.

> **Status:** skeleton only. Most functions raise `NotImplementedError`
> and are marked `TODO(A)` or `TODO(B)`.

## Setup

Requires Python 3.11+ and Node 20+.

```bash
# Python package (editable) + dev tools
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

blackbox --help
blackbox check before/ after/
blackbox verify --db blackbox.db
blackbox serve --port 5000

pytest

# Dashboard
cd dashboard
npm install
npm run dev                      # http://localhost:5173, proxies /api to :5000
```

## Layout

```
blackbox/
  cli.py          argparse entry point (check, verify, serve)
  detector/       AST checks and before/after comparison
  recorder/       agent hooks, hash-chained ledger, integrity verification
  checkpoints/    git snapshots of the working tree
  api/            Flask API for the dashboard
dashboard/        React + Vite frontend
schemas/          JSON schemas: log_entry.json, red_flag.json
samples/          honest/ and cheating/ before/after code pairs
tests/            pytest suite
docs/             architecture.md, threat_model.md
```

## Who does what

| Person A | Person B |
|---|---|
| `blackbox/detector/` | `blackbox/recorder/` |
| `samples/honest/`, `samples/cheating/` | `blackbox/api/` |
| `tests/test_detector.py` | `dashboard/` |
| `blackbox check` command | `tests/test_ledger.py` |
| | `blackbox verify` and `blackbox serve` commands |

Shared: `cli.py`, `checkpoints/`, `schemas/`, `docs/`, CI.

The JSON schemas in `schemas/` are the contract between the two halves.
Agree on any change before making it.

## Rules

- Never commit secrets, API keys, `.env` files or local `.db` files
  (`.gitignore` covers them).
- Keep CI green: `pytest` must pass before merging.
