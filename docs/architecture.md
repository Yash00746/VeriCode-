# Architecture (draft)

```
AI agent ──hooks──▶ recorder ──▶ ledger (SQLite, hash-chained)
   │                                   │
   └──▶ checkpoints (git snapshots)    ├──▶ verify (integrity check)
              │                        │
              ▼                        ▼
          detector ──red flags──▶ api (Flask) ──▶ dashboard (React + Vite)
```

## Components

| Component | Path | Owner | Role |
|---|---|---|---|
| CLI | `blackbox/cli.py` | shared | `blackbox check / verify / serve` |
| Detector | `blackbox/detector/` | A | AST checks and before/after comparison |
| Recorder | `blackbox/recorder/` | B | Hooks, hash-chained ledger, verification |
| Checkpoints | `blackbox/checkpoints/` | shared | Git snapshots of the working tree |
| API | `blackbox/api/` | B | JSON endpoints for the dashboard |
| Dashboard | `dashboard/` | B | Timeline of agent actions and red flags |

## Data contracts

The two halves meet at the JSON schemas in `schemas/`:

- `log_entry.json` — written by the recorder, read by the API.
- `red_flag.json` — produced by the detector, read by the CLI and API.

Change a schema only with agreement from both people.

## TODO

- Decide how hooks receive events (agent hook config, wrapper process, or file watcher).
- Decide where red flags are stored (same SQLite file, separate table?).
