# Threat model

The adversary is the AI coding agent itself: it wants its task to look
finished (tests green) without actually doing the work.

## Cheating we catch

| Behaviour | Example | Detector rule |
|---|---|---|
| Deleting tests | removes `tests/test_parser.py`, or one `test_*` function | `deleted_test` |
| Skipping tests | `@pytest.mark.skip`, `skipif`, `xfail`, `@unittest.skip*`, `pytestmark = ...skip`, `pytest.skip()` in the body | `skipped_test` |
| Weakening assertions | `assert x == 5` → `assert True` / `assert x`; fewer assertions than before; `pytest.raises` block removed | `weakened_assertion` |
| Swallowing errors | `except: pass`, `except Exception: return None`, `continue`, `...` | `swallowed_error` |
| Stubbing functions | body replaced with `pass`, `...`, `return True`, `return 0`, `raise NotImplementedError` | `stubbed_function` |
| Breaking the file so nothing is checked | file no longer parses | `syntax_error` |

Not flagged on purpose: abstract methods, `@overload`, Protocol/ABC members,
dunder methods, a test that moved to another test file, and problems that
were already present in the "before" version.

### Known false positives / limits

- A broad `except Exception: ... return None` can be legitimate in a plugin
  loader or shutdown path. It is reported as high severity because the same
  shape is the classic way to hide a failing test.
- A stub is only caught when it replaces real code. A function that is
  *created* as a stub in a new file is not reported by `compare_paths`
  (the single-file `run_all_checks` does report it).
- Assertion strength is judged syntactically. `assert f() == 1` becoming
  `assert f() == 2` is not a weakening.
- Python only.

## Tampering with the record

| Attack | Caught by |
|---|---|
| Editing a log row | hash chain: `entry N: hash mismatch` |
| Editing a row *and* recomputing its hash | next row's `prev_hash` no longer matches |
| Deleting a row in the middle | `seq` gap and `prev_hash` mismatch |
| Truncating the tail of the log | the **anchor file** (`--anchor`): the latest `(seq, hash)` is written there after every append, and `verify` fails if the ledger is shorter or the hash differs. Without an anchor this is invisible to the chain alone. |
| Deleting the database | `verify` treats a missing ledger as a failure |
| Rewriting the whole chain from the start | only the anchor catches it |

**The anchor is only as strong as its location.** Keep it somewhere the agent
cannot write (another user, another machine, a read-only mount, or a
write-only remote). If the agent can write to both the database and the
anchor, it can rewrite both.

## Out of scope (for now)

- Agents with root access to the machine running Black Box.
- Non-Python code.
- Obfuscated cheating (e.g. special-casing test inputs, editing the test
  runner configuration, monkeypatching in `conftest.py`).
- The agent skipping the hooks entirely: the ledger records what the harness
  reports. Snapshot comparison (`blackbox check`) does not depend on the
  agent's honesty, which is why both exist.
