"""Before/after comparison to spot cheating that only shows up in a diff.

Examples: a test file deleted, test functions removed, assertions weakened,
a real function body replaced by a stub.

Owner: person A.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

RedFlag = dict[str, Any]


def find_deleted_tests(before: Path, after: Path) -> list[RedFlag]:
    """Flag test files or test functions present in `before` but missing in `after`.

    TODO(A): collect test_* functions from both trees and diff them.
    """
    raise NotImplementedError


def find_weakened_assertions(before_src: str, after_src: str, filename: str) -> list[RedFlag]:
    """Flag tests whose assertion count dropped or whose asserts became trivial.

    TODO(A): implement.
    """
    raise NotImplementedError


def compare_paths(before: Path, after: Path) -> list[RedFlag]:
    """Compare two files or directories and return all red flags.

    Runs the diff-based checks here plus ast_checks.run_all_checks on every
    changed file.

    TODO(A): implement.
    """
    raise NotImplementedError
