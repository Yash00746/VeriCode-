# Architecture

```
AI agent ──hooks / `blackbox record`──▶ recorder ──▶ ledger (SQLite, hash-chained)
   │                                                      │
   └──▶ checkpoints (git snapshots)                       ├──▶ verify (integrity check)
              │                                           │
              ▼                                           ▼
          detector ──red flags (red_flags table)──▶ api (Flask, read-only) ──▶ dashboard (React + Vite)
```

## Components

| Component | Path | Role |
|---|---|---|
| CLI | `blackbox/cli.py` | `check`, `verify`, `serve`, `record`, `snapshot` |
| Detector | `blackbox/detector/` | `ast_checks.py`: single-file rules. `compare.py`: before/after diff rules, and runs the AST rules on changed files |
| Recorder | `blackbox/recorder/` | `hooks.py` builds entries, `ledger.py` stores them, `verify.py` checks them |
| Checkpoints | `blackbox/checkpoints/` | Git snapshots of the working tree, exported for the detector |
| API | `blackbox/api/` | JSON endpoints for the dashboard |
| Dashboard | `dashboard/` | Sessions, timeline, red flags and an integrity badge |

## Data contracts

- `schemas/log_entry.json`: written by the recorder, read by the API. Tests validate every stored entry against it.
- `schemas/red_flag.json`: produced by the detector, read by the CLI and API. Tests validate every flag against it.

Change a schema only together with the code on both sides of it.

## Decisions

**How hooks receive events.** Three entry points, all ending in `hooks.record_event`:
the Python functions `on_tool_call`, `on_file_edit`, ... for a harness written in
Python; the `blackbox record` command for anything else (e.g. a Claude Code hook
that shells out); and the `BLACKBOX_DB` / `BLACKBOX_ANCHOR` environment variables
so hook processes need no configuration beyond the environment.

**Hash definition.** `sha256(canonical_json({seq, timestamp, session_id, agent, action, payload}) + prev_hash)`,
where canonical JSON has sorted keys and no whitespace. The first entry's
`prev_hash` is 64 zeros.

**Concurrency.** `Ledger.append` reads the chain tip and inserts in one
`BEGIN IMMEDIATE` transaction, so several hook processes can write at once
without forking the chain.

**Where red flags are stored.** In a separate `red_flags` table in the same SQLite
file, keyed by session. Flags are derived data (the detector can regenerate them
from the code) so they are deliberately *not* part of the hash chain.
`blackbox check --session ID --db FILE` stores them.

**What counts as a new finding.** `compare_paths` only reports AST-level findings
that did not already exist in the "before" version (matched by rule, symbol and
code, not by line number). A `stubbed_function` is only reported when a function
that had real code before now has a stub body.

**API is read-only.** It opens the database with SQLite's `mode=ro` on each
request, so serving the dashboard cannot alter the record.

**Snapshots.** `take_snapshot` builds a parentless commit from a temporary index
and keeps it alive with a ref under `refs/blackbox/snapshots/`. HEAD, the user's
index, branches and the stash are untouched. Files ignored by `.gitignore` are
not captured.

## Typical flow

```bash
blackbox snapshot take before --session S1 --db blackbox.db --anchor ../anchor.json
# ... agent runs; its harness calls `blackbox record` for each action ...
blackbox snapshot take after  --session S1 --db blackbox.db --anchor ../anchor.json
blackbox snapshot export <before-sha> /tmp/before
blackbox snapshot export <after-sha>  /tmp/after
blackbox check /tmp/before /tmp/after --session S1 --db blackbox.db --anchor ../anchor.json
blackbox verify --db blackbox.db --anchor ../anchor.json
blackbox serve  --db blackbox.db --anchor ../anchor.json
```
