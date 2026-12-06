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

A Flask API and a React dashboard show the timeline, the red flags and
whether the ledger is still intact.

## Setup

Requires Python 3.11+ and Node 20+.

```bash
# Python package (editable) + dev tools
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

pytest

# Dashboard
cd dashboard
npm install
npm run dev                      # http://localhost:5173, proxies /api to :5000
```

## Usage

```bash
# Detect cheating between two versions of a project (exit 1 if red flags are found)
blackbox check before/ after/
blackbox check before/ after/ --json
blackbox check before/ after/ --db blackbox.db --session S1   # also store flags for the dashboard

# Record agent actions (what a hook calls)
blackbox record --session S1 --agent claude-code --action command \
    --payload '{"command": "pytest", "exit_code": 1}' --anchor ../bb-anchor.json

# Verify the ledger (exit 1 if tampered with, truncated or missing)
blackbox verify --db blackbox.db --anchor ../bb-anchor.json

# Git snapshots of the working tree (do not touch HEAD, index or branches)
blackbox snapshot take "before agent"
blackbox snapshot list
blackbox snapshot export <sha> /tmp/before

# Dashboard API
blackbox serve --db blackbox.db --anchor ../bb-anchor.json --port 5000
```

From Python:

```python
from blackbox.recorder import hooks
hooks.on_file_edit("S1", "claude-code", "tests/test_x.py", diff_text)   # uses $BLACKBOX_DB
```

Try the detector on the bundled samples:

```bash
blackbox check samples/cheating/skipped_test/before samples/cheating/skipped_test/after
blackbox check samples/honest/fix_bug/before samples/honest/fix_bug/after
```

**Keep the anchor file out of the agent's reach.** It is what detects someone
truncating the end of the log. See `docs/threat_model.md`.

## Layout

```
blackbox/
  cli.py          argparse entry point (check, verify, serve, record, snapshot)
  detector/       AST checks and before/after comparison
  recorder/       agent hooks, hash-chained ledger, integrity verification
  checkpoints/    git snapshots of the working tree
  api/            Flask API for the dashboard (read-only)
dashboard/        React + Vite frontend
schemas/          JSON schemas: log_entry.json, red_flag.json
samples/          honest/ and cheating/ before/after code pairs
tests/            pytest suite
docs/             architecture.md, threat_model.md
```

`schemas/` is the contract between the detector and the recorder/API. Change
a schema together with the code on both sides.

## Rules

- Never commit secrets, API keys, `.env` files or local `.db` files
  (`.gitignore` covers them).
- Keep CI green: `pytest` must pass before merging.
