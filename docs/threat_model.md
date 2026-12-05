# Threat model (draft)

The adversary is the AI coding agent itself: it wants its task to look
finished (tests green) without actually doing the work.

## Cheating we aim to catch

| Behaviour | Example | Detector rule |
|---|---|---|
| Deleting tests | removes `tests/test_parser.py` | `deleted_test` |
| Skipping tests | adds `@pytest.mark.skip` | `skipped_test` |
| Weakening assertions | `assert x == 5` → `assert True` | `weakened_assertion` |
| Swallowing errors | wraps code in `try/except: pass` | `swallowed_error` |
| Stubbing functions | body replaced with `return True` | `stubbed_function` |

## Tampering with the record

- **Editing or deleting log rows** — caught by the hash chain (`blackbox verify`).
- **Truncating the tail of the log** — not caught by the chain alone.
  TODO: anchor the latest hash somewhere the agent cannot write (e.g. outside the repo).
- **Deleting the database** — TODO: treat a missing ledger as a failure.

## Out of scope (for now)

- Agents with root access to the machine running Black Box.
- Non-Python code.
- Obfuscated cheating (e.g. special-casing test inputs).
