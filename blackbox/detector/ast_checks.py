"""AST-based checks run on a single Python source file.

Each check returns a list of red-flag dicts that match schemas/red_flag.json.

Owner: person A.
"""

from __future__ import annotations

import ast
from typing import Any

RedFlag = dict[str, Any]


def parse_source(source: str, filename: str = "<unknown>") -> ast.Module:
    """Parse Python source into an AST.

    TODO(A): handle SyntaxError and report it instead of crashing.
    """
    raise NotImplementedError


def find_swallowed_errors(tree: ast.Module, filename: str) -> list[RedFlag]:
    """Flag `except` blocks that hide errors, e.g. `except: pass`.

    TODO(A): walk ast.ExceptHandler nodes; flag handlers whose body is only
    pass / ... / return None / continue.
    """
    raise NotImplementedError


def find_stubbed_functions(tree: ast.Module, filename: str) -> list[RedFlag]:
    """Flag functions whose body was replaced with a stub.

    Examples: `pass`, `...`, `return True`, `return 0`, `raise NotImplementedError`.

    TODO(A): decide which stubs count as cheating vs. legitimate abstract methods.
    """
    raise NotImplementedError


def find_skipped_tests(tree: ast.Module, filename: str) -> list[RedFlag]:
    """Flag disabled tests: @pytest.mark.skip, @unittest.skip, `assert True`.

    TODO(A): implement.
    """
    raise NotImplementedError


def run_all_checks(source: str, filename: str) -> list[RedFlag]:
    """Run every single-file check and return all red flags.

    TODO(A): call each check above and merge the results.
    """
    raise NotImplementedError
