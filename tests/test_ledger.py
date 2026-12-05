"""Tests for the recorder ledger (person B)."""

import pytest


@pytest.mark.skip(reason="TODO(B): ledger not implemented yet")
def test_append_links_hashes(tmp_path):
    """Each appended entry's prev_hash equals the previous entry's hash."""


@pytest.mark.skip(reason="TODO(B): ledger not implemented yet")
def test_verify_detects_edited_entry(tmp_path):
    """Editing a row directly in SQLite makes verify_ledger fail."""
