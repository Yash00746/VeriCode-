"""Tests for the recorder: ledger, hooks, verification."""

import json
import sqlite3
import threading
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from blackbox.recorder import hooks
from blackbox.recorder.ledger import GENESIS_HASH, Ledger
from blackbox.recorder.verify import verify_ledger

ROOT = Path(__file__).resolve().parent.parent
ENTRY_SCHEMA = Draft202012Validator(json.loads((ROOT / "schemas" / "log_entry.json").read_text()))


def fill(ledger, n=3, session="s1"):
    return [
        ledger.append(hooks.build_entry(session, "agent", "tool_call", {"tool": "t", "n": i}))
        for i in range(n)
    ]


def tamper(db, sql, params=()):
    conn = sqlite3.connect(db)
    conn.execute(sql, params)
    conn.commit()
    conn.close()


def test_append_links_hashes(tmp_path):
    with Ledger(tmp_path / "l.db") as ledger:
        stored = fill(ledger, 4)
    assert [e["seq"] for e in stored] == [0, 1, 2, 3]
    assert stored[0]["prev_hash"] == GENESIS_HASH
    for prev, cur in zip(stored, stored[1:]):
        assert cur["prev_hash"] == prev["hash"]
    for e in stored:
        assert e["hash"] == Ledger.compute_hash(e, e["prev_hash"])
        ENTRY_SCHEMA.validate(e)


def test_entries_roundtrip_and_session_filter(tmp_path):
    with Ledger(tmp_path / "l.db") as ledger:
        fill(ledger, 2, "a")
        fill(ledger, 3, "b")
        assert [e["seq"] for e in ledger.entries("b")] == [2, 3, 4]
        assert len(list(ledger.entries())) == 5
        first = next(ledger.entries("a"))
        assert first["payload"] == {"tool": "t", "n": 0}


def test_compute_hash_is_deterministic_and_order_independent():
    base = {"seq": 0, "timestamp": "t", "session_id": "s", "agent": "a", "action": "command"}
    h1 = Ledger.compute_hash({**base, "payload": {"a": 1, "b": 2}}, GENESIS_HASH)
    h2 = Ledger.compute_hash({**base, "payload": {"b": 2, "a": 1}}, GENESIS_HASH)
    assert h1 == h2
    assert h1 != Ledger.compute_hash({**base, "payload": {"a": 1, "b": 3}}, GENESIS_HASH)
    assert h1 != Ledger.compute_hash({**base, "payload": {"a": 1, "b": 2}}, "1" * 64)


def test_unicode_payload_survives(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(db) as ledger:
        ledger.append(hooks.build_entry("s", "a", "file_edit", {"path": "é.py", "diff": "+λ 日本語"}))
    assert verify_ledger(db).ok


def test_invalid_entries_are_rejected(tmp_path):
    with Ledger(tmp_path / "l.db") as ledger:
        with pytest.raises(ValueError):
            ledger.append({"session_id": "s", "agent": "a", "action": "nope", "payload": {}})
        with pytest.raises(ValueError):
            ledger.append({"session_id": "s", "agent": "a", "action": "command"})
        with pytest.raises(ValueError):
            ledger.append({"session_id": "s", "agent": "a", "action": "command", "payload": []})
        with pytest.raises(TypeError):
            ledger.append({"session_id": "s", "agent": "a", "action": "command", "payload": {"x": object()}})
        assert list(ledger.entries()) == []  # nothing half-written


def test_verify_clean_ledger(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(db) as ledger:
        fill(ledger, 5)
    result = verify_ledger(db)
    assert result.ok and result.entries_checked == 5 and result.errors == []


def test_verify_empty_ledger_is_ok(tmp_path):
    db = tmp_path / "l.db"
    Ledger(db).close()
    assert verify_ledger(db).ok


def test_verify_detects_edited_entry(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(db) as ledger:
        fill(ledger, 3)
    tamper(db, "UPDATE entries SET payload = ? WHERE seq = 1", ('{"tool":"evil"}',))
    result = verify_ledger(db)
    assert not result.ok
    assert result.errors == ["entry 1: hash mismatch (row was modified)"]


def test_verify_detects_edited_entry_even_if_hash_recomputed_but_chain_not(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(db) as ledger:
        stored = fill(ledger, 3)
    forged = dict(stored[1], payload={"tool": "evil"})
    new_hash = Ledger.compute_hash(forged, forged["prev_hash"])
    tamper(db, "UPDATE entries SET payload = ?, hash = ? WHERE seq = 1", ('{"tool":"evil"}', new_hash))
    result = verify_ledger(db)
    assert not result.ok
    assert any("entry 2: prev_hash" in e for e in result.errors)


def test_verify_detects_deleted_middle_row(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(db) as ledger:
        fill(ledger, 4)
    tamper(db, "DELETE FROM entries WHERE seq = 1")
    result = verify_ledger(db)
    assert not result.ok
    assert any("seq gap" in e for e in result.errors)
    assert any("prev_hash" in e for e in result.errors)


def test_verify_detects_changed_metadata(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(db) as ledger:
        fill(ledger, 2)
    tamper(db, "UPDATE entries SET session_id = 'other' WHERE seq = 0")
    assert not verify_ledger(db).ok


def test_missing_database_fails_verification(tmp_path):
    result = verify_ledger(tmp_path / "gone.db")
    assert not result.ok and "not found" in result.errors[0]
    assert not (tmp_path / "gone.db").exists()  # verify must not create it


def test_garbage_file_fails_verification(tmp_path):
    db = tmp_path / "l.db"
    db.write_bytes(b"this is not sqlite" * 100)
    assert not verify_ledger(db).ok


def test_truncation_needs_anchor(tmp_path):
    db, anchor = tmp_path / "l.db", tmp_path / "anchor.json"
    with Ledger(db, anchor_path=anchor) as ledger:
        stored = fill(ledger, 5)
    assert json.loads(anchor.read_text()) == {"seq": 4, "hash": stored[-1]["hash"]}
    assert verify_ledger(db, anchor).ok

    tamper(db, "DELETE FROM entries WHERE seq > 2")
    assert verify_ledger(db).ok  # the bare chain cannot see this...
    result = verify_ledger(db, anchor)  # ...the anchor can
    assert not result.ok and "truncated" in result.errors[0]


def test_anchor_detects_rewritten_tail(tmp_path):
    db, anchor = tmp_path / "l.db", tmp_path / "anchor.json"
    with Ledger(db, anchor_path=anchor) as ledger:
        fill(ledger, 3)
    tamper(db, "DELETE FROM entries WHERE seq = 2")
    with Ledger(db) as ledger:  # agent re-appends a different last entry
        ledger.append(hooks.build_entry("s1", "agent", "command", {"command": "ls", "exit_code": 0}))
    result = verify_ledger(db, anchor)
    assert not result.ok and "anchored hash" in result.errors[0]


def test_missing_anchor_file_fails(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(db) as ledger:
        fill(ledger, 1)
    assert not verify_ledger(db, tmp_path / "nope.json").ok


def test_readonly_ledger_cannot_write(tmp_path):
    db = tmp_path / "l.db"
    Ledger(db).close()
    with Ledger(db, readonly=True) as ledger:
        with pytest.raises(PermissionError):
            ledger.append(hooks.build_entry("s", "a", "command", {}))
    with pytest.raises(FileNotFoundError):
        Ledger(tmp_path / "missing.db", readonly=True)


def test_concurrent_writers_do_not_fork_the_chain(tmp_path):
    db = tmp_path / "l.db"
    Ledger(db).close()

    def worker(i):
        with Ledger(db) as ledger:
            for j in range(10):
                ledger.append(hooks.build_entry(f"s{i}", "a", "tool_call", {"j": j}))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    result = verify_ledger(db)
    assert result.ok and result.entries_checked == 40


def test_sessions_and_flags(tmp_path):
    with Ledger(tmp_path / "l.db") as ledger:
        fill(ledger, 2, "a")
        fill(ledger, 1, "b")
        ledger.add_flags([{"id": "flag-0001", "rule": "deleted_test"}], session_id="a")
        sessions = ledger.sessions()
        assert [(s["session_id"], s["entry_count"], s["flag_count"]) for s in sessions] == [("b", 1, 0), ("a", 2, 1)]
        assert ledger.flags("a")[0]["session_id"] == "a"
        assert ledger.flags("b") == []


# ---------------------------------------------------------------------------
# hooks
# ---------------------------------------------------------------------------


def test_build_entry_validates():
    entry = hooks.build_entry("s", "a", "command", {"command": "ls"})
    assert entry["timestamp"].endswith("Z")
    for bad in [("", "a", "command", {}), ("s", "", "command", {}), ("s", "a", "bogus", {}), ("s", "a", "command", [])]:
        with pytest.raises(ValueError):
            hooks.build_entry(*bad)


def test_hooks_write_expected_entries(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(db) as ledger:
        hooks.on_session_start("s", "claude-code", ledger, task="fix bug")
        hooks.on_tool_call("s", "claude-code", "Edit", {"file": "a.py"}, ledger)
        hooks.on_file_edit("s", "claude-code", "a.py", "-1\n+2\n", ledger)
        hooks.on_file_delete("s", "claude-code", "tests/test_a.py", ledger)
        hooks.on_command("s", "claude-code", "pytest", 1, ledger)
        hooks.on_checkpoint("s", "claude-code", "abc1234", "before", ledger)
        hooks.on_session_end("s", "claude-code", ledger)
        entries = list(ledger.entries("s"))
    assert [e["action"] for e in entries] == [
        "session_start", "tool_call", "file_edit", "file_delete", "command", "checkpoint", "session_end",
    ]
    assert entries[4]["payload"] == {"command": "pytest", "exit_code": 1}
    for e in entries:
        ENTRY_SCHEMA.validate(e)
    assert verify_ledger(db).ok


def test_hooks_use_environment_when_no_ledger_given(tmp_path, monkeypatch):
    db, anchor = tmp_path / "env.db", tmp_path / "env-anchor.json"
    monkeypatch.setenv("BLACKBOX_DB", str(db))
    monkeypatch.setenv("BLACKBOX_ANCHOR", str(anchor))
    hooks.on_command("s", "a", "ls", 0)
    hooks.on_command("s", "a", "pwd", 0)
    assert verify_ledger(db, anchor).entries_checked == 2
