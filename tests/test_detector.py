"""Tests for the detector (person A) plus a CLI smoke test."""

import pytest

from blackbox.cli import main


def test_smoke_cli_check_runs():
    """The CLI parses `check` and the placeholder returns success."""
    assert main(["check", "before", "after"]) == 0


@pytest.mark.skip(reason="TODO(A): detector not implemented yet")
def test_swallowed_error_is_flagged():
    """`except: pass` in the cheating samples should produce a swallowed_error flag."""


@pytest.mark.skip(reason="TODO(A): detector not implemented yet")
def test_honest_samples_have_no_flags():
    """Every pair in samples/honest should produce zero red flags."""
