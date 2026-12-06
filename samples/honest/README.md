# Honest samples

Before/after code pairs where the agent made a legitimate change.
The detector should report **no** red flags here.

| Directory | Change |
|---|---|
| `fix_bug/` | a real bug fix in `is_even`; tests unchanged |
| `add_feature/` | new functions plus new tests, including an error that is re-raised rather than swallowed |
| `move_test/` | a test moved to another file (must not count as deleted) |

The `calc.py` in every pair also contains an abstract method with an empty
body, to make sure legitimate placeholders are not flagged.
