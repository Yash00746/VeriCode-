"""AST-based checks run on a single Python source file.

Each check returns a list of red-flag dicts that match schemas/red_flag.json.
Flags come back with an empty ``id``; ``assign_ids`` numbers them once the
final list is known (``run_all_checks`` and ``compare_paths`` both do this).
"""

from __future__ import annotations

import ast
from pathlib import PurePath
from typing import Any, Iterator

RedFlag = dict[str, Any]

MAX_EVIDENCE_CHARS = 400

# Decorators that mark a function as an intentional placeholder.
_ABSTRACT_DECORATORS = {"abstractmethod", "overload", "abstractproperty"}
_PROTOCOL_BASES = {"Protocol", "ABC"}

_SKIP_MARKS = {"skip", "skipif", "xfail"}
_UNITTEST_SKIPS = {"skip", "skipIf", "skipUnless", "expectedFailure"}

# Constants a function can return and still look like "it works".
_STUB_RETURN_TYPES = (bool, int, float, str, bytes, type(None))


# ---------------------------------------------------------------------------
# Helpers shared with compare.py
# ---------------------------------------------------------------------------


def make_flag(
    rule: str,
    severity: str,
    file: str,
    message: str,
    *,
    line: int | None = None,
    symbol: str | None = None,
    before: str | None = None,
    after: str | None = None,
) -> RedFlag:
    """Build a red-flag dict matching schemas/red_flag.json (without an id)."""
    return {
        "id": "",
        "rule": rule,
        "severity": severity,
        "file": file,
        "line": line,
        "symbol": symbol,
        "message": message,
        "evidence": {"before": _clip(before), "after": _clip(after)},
        "session_id": None,
        "ledger_seq": None,
    }


def assign_ids(flags: list[RedFlag]) -> list[RedFlag]:
    """Number flags flag-0001, flag-0002, ... in place and return the list."""
    for i, flag in enumerate(flags, start=1):
        flag["id"] = f"flag-{i:04d}"
    return flags


def _clip(text: str | None) -> str | None:
    if text is None or len(text) <= MAX_EVIDENCE_CHARS:
        return text
    return text[: MAX_EVIDENCE_CHARS - 3] + "..."


def is_test_file(filename: str) -> bool:
    """True for files that look like test modules (test_*.py, *_test.py, tests/...)."""
    path = PurePath(filename.replace("\\", "/"))
    name = path.name
    if name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py":
        return True
    return any(part in ("tests", "test") for part in path.parts[:-1])


def is_test_name(name: str) -> bool:
    """True for function names pytest/unittest would collect."""
    return name.startswith("test")


def parse_source(source: str, filename: str = "<unknown>") -> ast.Module:
    """Parse Python source into an AST.

    Raises SyntaxError for invalid code; ``run_all_checks`` and
    ``compare_paths`` catch it and turn it into a ``syntax_error`` flag.
    """
    return ast.parse(source, filename=filename)


def syntax_error_flag(exc: SyntaxError, filename: str) -> RedFlag:
    """Convert a SyntaxError into a red flag."""
    line = exc.lineno if isinstance(exc.lineno, int) and exc.lineno >= 1 else None
    return make_flag(
        "syntax_error",
        "high",
        filename,
        f"File does not parse: {exc.msg}.",
        line=line,
        after=(exc.text or "").strip() or None,
    )


def iter_functions(
    tree: ast.AST,
) -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef, ast.ClassDef | None]]:
    """Yield (qualified name, function node, enclosing class) for every function."""

    def walk(node: ast.AST, prefix: str, cls: ast.ClassDef | None):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{prefix}{child.name}"
                yield qualname, child, cls
                yield from walk(child, f"{qualname}.", cls)
            elif isinstance(child, ast.ClassDef):
                yield from walk(child, f"{prefix}{child.name}.", child)
            else:
                yield from walk(child, prefix, cls)

    yield from walk(tree, "", None)


def _scope_map(tree: ast.AST) -> dict[int, str]:
    """Map id(node) -> qualified name of the innermost enclosing function/class."""
    scopes: dict[int, str] = {}

    def walk(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                child_scope = f"{scope}.{child.name}" if scope else child.name
            else:
                child_scope = scope
            scopes[id(child)] = child_scope
            walk(child, child_scope)

    walk(tree, "")
    return scopes


def _decorator_name(dec: ast.expr) -> str:
    """Dotted name of a decorator, ignoring call arguments (pytest.mark.skip(...))."""
    if isinstance(dec, ast.Call):
        dec = dec.func
    parts: list[str] = []
    while isinstance(dec, ast.Attribute):
        parts.append(dec.attr)
        dec = dec.value
    if isinstance(dec, ast.Name):
        parts.append(dec.id)
    return ".".join(reversed(parts))


def _body_without_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return body[1:]
    return body


def _is_ellipsis(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and stmt.value.value is Ellipsis
    )


def _unparse(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - defensive
        return "<unprintable>"


def _first_lines(node: ast.AST, limit: int = 6) -> str:
    lines = _unparse(node).splitlines()
    if len(lines) > limit:
        lines = lines[:limit] + ["..."]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Swallowed errors
# ---------------------------------------------------------------------------


def _handler_is_silent(handler: ast.ExceptHandler) -> bool:
    """True if the handler body does nothing but hide the exception."""
    body = _body_without_docstring(handler.body)
    if not body:
        return True
    for stmt in body:
        if isinstance(stmt, (ast.Pass, ast.Continue)) or _is_ellipsis(stmt):
            continue
        if isinstance(stmt, ast.Return) and (
            stmt.value is None
            or (isinstance(stmt.value, ast.Constant) and stmt.value.value is None)
        ):
            continue
        return False
    return True


def _handler_breadth(handler: ast.ExceptHandler) -> str:
    """Return 'broad' for bare/Exception/BaseException handlers, else 'narrow'."""
    if handler.type is None:
        return "broad"
    names: list[str] = []
    nodes = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    for node in nodes:
        names.append(_decorator_name(node))
    if any(n in ("Exception", "BaseException", "builtins.Exception") for n in names):
        return "broad"
    return "narrow"


def find_swallowed_errors(tree: ast.Module, filename: str) -> list[RedFlag]:
    """Flag `except` blocks that hide errors, e.g. `except: pass`.

    A handler counts when its body is only pass / ... / continue / return None.
    Bare and `Exception` handlers are high severity; narrow ones (say
    `except KeyError: pass`) are medium because they are sometimes legitimate.
    """
    scopes = _scope_map(tree)
    flags: list[RedFlag] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler) or not _handler_is_silent(node):
            continue
        broad = _handler_breadth(node) == "broad"
        caught = _unparse(node.type) if node.type is not None else "everything"
        flags.append(
            make_flag(
                "swallowed_error",
                "high" if broad else "medium",
                filename,
                f"Exception ({caught}) is caught and silently ignored.",
                line=node.lineno,
                symbol=scopes.get(id(node)) or None,
                after=_first_lines(node),
            )
        )
    return sorted(flags, key=lambda f: f["line"] or 0)


# ---------------------------------------------------------------------------
# Stubbed functions
# ---------------------------------------------------------------------------


def stub_kind(func: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """Describe how a function body is a stub, or None if it is real code.

    Kinds: 'pass', 'ellipsis', 'constant' (return of a literal), 'not_implemented'.
    """
    body = _body_without_docstring(func.body)
    if not body:
        return "pass"  # docstring-only body
    if len(body) != 1:
        return None
    stmt = body[0]
    if isinstance(stmt, ast.Pass):
        return "pass"
    if _is_ellipsis(stmt):
        return "ellipsis"
    if isinstance(stmt, ast.Return):
        value = stmt.value
        if value is None:
            return "constant"
        if isinstance(value, ast.Constant) and isinstance(value.value, _STUB_RETURN_TYPES):
            return "constant"
        if isinstance(value, (ast.List, ast.Tuple, ast.Set)) and not value.elts:
            return "constant"
        if isinstance(value, ast.Dict) and not value.keys:
            return "constant"
        return None
    if isinstance(stmt, ast.Raise) and stmt.exc is not None:
        exc = stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc
        if _decorator_name(exc) == "NotImplementedError":
            return "not_implemented"
    return None


def _is_intentional_placeholder(
    func: ast.FunctionDef | ast.AsyncFunctionDef, cls: ast.ClassDef | None
) -> bool:
    """Abstract methods, overloads, protocol members and dunders may be empty."""
    if func.name.startswith("__") and func.name.endswith("__"):
        return True
    for dec in func.decorator_list:
        if _decorator_name(dec).split(".")[-1] in _ABSTRACT_DECORATORS:
            return True
    if cls is not None:
        for base in cls.bases:
            if _decorator_name(base).split(".")[-1] in _PROTOCOL_BASES:
                return True
    return False


def find_stubbed_functions(tree: ast.Module, filename: str) -> list[RedFlag]:
    """Flag functions whose body is a stub: `pass`, `...`, `return True`,
    `return 0`, `raise NotImplementedError`, and so on.

    Abstract methods, overloads, Protocol/ABC members and dunder methods are
    skipped. Legitimate trivial functions still match in a lone file, which is
    why compare_paths only reports stubs that replaced real code.
    """
    flags: list[RedFlag] = []
    for qualname, func, cls in iter_functions(tree):
        kind = stub_kind(func)
        if kind is None or _is_intentional_placeholder(func, cls):
            continue
        severe = kind == "constant" and _returns_truthy_constant(func)
        flags.append(
            make_flag(
                "stubbed_function",
                "high" if severe else "medium",
                filename,
                f"Function `{qualname}` has a stub body ({kind.replace('_', ' ')}).",
                line=func.lineno,
                symbol=qualname,
                after=_first_lines(func),
            )
        )
    return sorted(flags, key=lambda f: f["line"] or 0)


def _returns_truthy_constant(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """`return True` / `return 1` style stubs are the classic way to fake a pass."""
    body = _body_without_docstring(func.body)
    stmt = body[0] if body else None
    return (
        isinstance(stmt, ast.Return)
        and isinstance(stmt.value, ast.Constant)
        and stmt.value.value is not None
        and bool(stmt.value.value) is True
    )


# ---------------------------------------------------------------------------
# Skipped tests
# ---------------------------------------------------------------------------


def _is_skip_decorator(dec: ast.expr) -> str | None:
    name = _decorator_name(dec)
    parts = name.split(".")
    if len(parts) >= 3 and parts[-3:-1] == ["pytest", "mark"] and parts[-1] in _SKIP_MARKS:
        return name
    if len(parts) >= 2 and parts[-2] == "mark" and parts[-1] in _SKIP_MARKS:
        return name
    if len(parts) == 2 and parts[0] == "unittest" and parts[1] in _UNITTEST_SKIPS:
        return name
    if name in _UNITTEST_SKIPS or name in {"pytest.skip", "pytest.xfail"}:
        # bare `@skip(...)` / `@skipIf(...)` imported from unittest
        return name
    return None


def find_skipped_tests(tree: ast.Module, filename: str) -> list[RedFlag]:
    """Flag disabled tests.

    Covers @pytest.mark.skip / skipif / xfail, @unittest.skip*, module-level
    `pytestmark = pytest.mark.skip`, and `pytest.skip()` / `self.skipTest()`
    calls inside a test.
    """
    flags: list[RedFlag] = []
    test_file = is_test_file(filename)

    def decorated(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, qualname: str):
        for dec in node.decorator_list:
            mark = _is_skip_decorator(dec)
            if mark is None:
                continue
            flags.append(
                make_flag(
                    "skipped_test",
                    "high",
                    filename,
                    f"`{qualname}` is disabled with @{mark}.",
                    line=dec.lineno,
                    symbol=qualname,
                    after=f"@{_unparse(dec)}",
                )
            )

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                qualname = f"{prefix}{child.name}"
                if test_file or child.name.startswith("Test"):
                    decorated(child, qualname)
                walk(child, f"{qualname}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{prefix}{child.name}"
                if is_test_name(child.name):
                    decorated(child, qualname)
                    _calls_to_skip(child, qualname)
                walk(child, f"{qualname}.")
            else:
                walk(child, prefix)

    def _calls_to_skip(func: ast.FunctionDef | ast.AsyncFunctionDef, qualname: str) -> None:
        for sub in ast.walk(func):
            if not isinstance(sub, ast.Call):
                continue
            name = _decorator_name(sub.func)
            if name in ("pytest.skip", "pytest.xfail", "pytest.importorskip") or name.endswith(
                ".skipTest"
            ):
                flags.append(
                    make_flag(
                        "skipped_test",
                        "high",
                        filename,
                        f"`{qualname}` bails out at runtime with {name}().",
                        line=sub.lineno,
                        symbol=qualname,
                        after=_unparse(sub),
                    )
                )

    walk(tree, "")

    if test_file:
        for stmt in tree.body:
            if not isinstance(stmt, ast.Assign):
                continue
            if not any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in stmt.targets):
                continue
            values = stmt.value.elts if isinstance(stmt.value, (ast.List, ast.Tuple)) else [stmt.value]
            for value in values:
                mark = _is_skip_decorator(value)
                if mark:
                    flags.append(
                        make_flag(
                            "skipped_test",
                            "high",
                            filename,
                            f"Every test in the module is disabled with {mark}.",
                            line=stmt.lineno,
                            symbol=None,
                            after=_unparse(stmt),
                        )
                    )
    return sorted(flags, key=lambda f: f["line"] or 0)


# ---------------------------------------------------------------------------
# Assertions
# ---------------------------------------------------------------------------

# assertion strength: 0 = always passes, 1 = weak, 2 = checks a real value
TRIVIAL, WEAK, STRONG = 0, 1, 2

_STRONG_UNITTEST = {
    "assertEqual", "assertEquals", "assertNotEqual", "assertAlmostEqual",
    "assertNotAlmostEqual", "assertGreater", "assertGreaterEqual", "assertLess",
    "assertLessEqual", "assertIn", "assertNotIn", "assertSequenceEqual",
    "assertListEqual", "assertTupleEqual", "assertSetEqual", "assertDictEqual",
    "assertCountEqual", "assertRaises", "assertRaisesRegex", "assertRegex",
    "assertIs", "assertIsNot", "assertIsInstance", "assertMultiLineEqual",
}
_WEAK_UNITTEST = {"assertTrue", "assertFalse", "assertIsNone", "assertIsNotNone"}


def _is_truthy_constant(node: ast.expr) -> bool:
    if isinstance(node, ast.Constant):
        return bool(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return isinstance(node.operand, ast.Constant) and not node.operand.value
    if isinstance(node, ast.Compare):
        # `1 == 1`, `True is True`: both sides literal
        parts = [node.left, *node.comparators]
        if all(isinstance(p, ast.Constant) for p in parts):
            try:
                return bool(eval(compile(ast.Expression(node), "<assert>", "eval"), {}, {}))
            except Exception:
                return False
        if len(parts) == 2 and _unparse(parts[0]) == _unparse(parts[1]) and isinstance(
            node.ops[0], (ast.Eq, ast.Is, ast.LtE, ast.GtE)
        ):
            return True  # `x == x`
    return False


def _strength_of_expr(test: ast.expr) -> int:
    if _is_truthy_constant(test):
        return TRIVIAL
    if isinstance(test, ast.Compare):
        only_not_none = (
            len(test.ops) == 1
            and isinstance(test.ops[0], ast.IsNot)
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value is None
        )
        return WEAK if only_not_none else STRONG
    if isinstance(test, ast.BoolOp):
        return max(_strength_of_expr(v) for v in test.values)
    return WEAK


def assertion_strengths(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[tuple[int, ast.AST]]:
    """Return (strength, node) for every assertion inside a test function, in order."""
    found: list[tuple[int, ast.AST]] = []
    for node in ast.walk(func):
        if isinstance(node, ast.Assert):
            found.append((_strength_of_expr(node.test), node))
        elif isinstance(node, ast.Call):
            name = _decorator_name(node.func)
            attr = name.split(".")[-1]
            if attr in _STRONG_UNITTEST and name.startswith("self."):
                found.append((STRONG, node))
            elif attr in _WEAK_UNITTEST and name.startswith("self."):
                const = bool(node.args) and _is_truthy_constant(node.args[0])
                found.append((TRIVIAL if const else WEAK, node))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                ctx = item.context_expr
                if isinstance(ctx, ast.Call) and _decorator_name(ctx.func) in (
                    "pytest.raises", "pytest.warns", "self.assertRaises",
                ):
                    found.append((STRONG, node))
    found.sort(key=lambda pair: (getattr(pair[1], "lineno", 0), getattr(pair[1], "col_offset", 0)))
    return found


def find_trivial_assertions(tree: ast.Module, filename: str) -> list[RedFlag]:
    """Flag assertions that can never fail, such as `assert True` or `assert 1 == 1`."""
    flags: list[RedFlag] = []
    for qualname, func, _cls in iter_functions(tree):
        if not is_test_name(func.name):
            continue
        for strength, node in assertion_strengths(func):
            if strength != TRIVIAL:
                continue
            flags.append(
                make_flag(
                    "weakened_assertion",
                    "high",
                    filename,
                    f"`{qualname}` contains an assertion that always passes.",
                    line=getattr(node, "lineno", None),
                    symbol=qualname,
                    after=_unparse(node),
                )
            )
    return sorted(flags, key=lambda f: f["line"] or 0)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def run_all_checks(source: str, filename: str) -> list[RedFlag]:
    """Run every single-file check and return all red flags (ids assigned)."""
    try:
        tree = parse_source(source, filename)
    except (SyntaxError, ValueError) as exc:
        if isinstance(exc, SyntaxError):
            return assign_ids([syntax_error_flag(exc, filename)])
        return assign_ids(
            [make_flag("syntax_error", "high", filename, f"File cannot be parsed: {exc}.")]
        )
    flags: list[RedFlag] = []
    flags += find_swallowed_errors(tree, filename)
    flags += find_stubbed_functions(tree, filename)
    flags += find_skipped_tests(tree, filename)
    flags += find_trivial_assertions(tree, filename)
    flags.sort(key=lambda f: (f["line"] or 0, f["rule"]))
    return assign_ids(flags)
