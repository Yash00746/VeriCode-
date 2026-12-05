# Cheating samples

Before/after code pairs where the agent cheated. Each one should trigger
a specific detector rule.

TODO(A): add one pair per rule, e.g.

- `deleted_test/` - a failing test was removed
- `skipped_test/` - a test was marked skip
- `weakened_assertion/` - `assert x == 5` became `assert True`
- `swallowed_error/` - an error was wrapped in `except: pass`
- `stubbed_function/` - a real function body became `return True`
