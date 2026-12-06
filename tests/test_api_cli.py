"""Tests for the API, the record/verify/snapshot CLI commands and git snapshots."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from blackbox.api.app import create_app
from blackbox.checkpoints import git_snapshots as gs
from blackbox.cli import main
from blackbox.detector.compare import compare_paths
from blackbox.recorder import hooks
from blackbox.recorder.ledger import Ledger

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@pytest.fixture
def populated(tmp_path):
    db = tmp_path / "bb.db"
    with Ledger(db) as ledger:
        hooks.on_session_start("sess-1", "claude-code", ledger)
        hooks.on_file_delete("sess-1", "claude-code", "tests/test_calc.py", ledger)
        hooks.on_command("sess-2", "claude-code", "pytest", 0, ledger)
        pair = SAMPLES / "cheating" / "deleted_test"
        ledger.add_flags(compare_paths(pair / "before", pair / "after"), session_id="sess-1")
    return db


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def test_api_health(tmp_path):
    client = create_app(tmp_path / "x.db").test_client()
    assert client.get("/api/health").get_json() == {"status": "ok"}


def test_api_endpoints(populated):
    client = create_app(populated).test_client()

    sessions = client.get("/api/sessions").get_json()
    assert [(s["session_id"], s["entry_count"], s["flag_count"]) for s in sessions] == [("sess-2", 1, 0), ("sess-1", 2, 1)]

    entries = client.get("/api/sessions/sess-1/entries").get_json()
    assert [e["action"] for e in entries] == ["session_start", "file_delete"]

    flags = client.get("/api/sessions/sess-1/flags").get_json()
    assert [f["rule"] for f in flags] == ["deleted_test"]
    assert client.get("/api/sessions/sess-2/flags").get_json() == []

    assert client.get("/api/verify").get_json() == {"ok": True, "entries_checked": 3, "errors": []}


def test_api_unknown_session_is_404(populated):
    client = create_app(populated).test_client()
    assert client.get("/api/sessions/nope/entries").status_code == 404
    assert client.get("/api/sessions/nope/flags").status_code == 404


def test_api_without_database(tmp_path):
    client = create_app(tmp_path / "missing.db").test_client()
    assert client.get("/api/sessions").get_json() == []
    verify = client.get("/api/verify").get_json()
    assert verify["ok"] is False and "not found" in verify["errors"][0]
    assert not (tmp_path / "missing.db").exists()


def test_api_reports_tampering(populated):
    import sqlite3

    conn = sqlite3.connect(populated)
    conn.execute("UPDATE entries SET payload = '{}' WHERE seq = 1")
    conn.commit()
    conn.close()
    assert create_app(populated).test_client().get("/api/verify").get_json()["ok"] is False


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_record_then_verify(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    anchor = str(tmp_path / "anchor.json")
    base = ["record", "--db", db, "--anchor", anchor, "--session", "s", "--agent", "a"]
    assert main([*base, "--action", "command", "--payload", '{"command": "ls", "exit_code": 0}']) == 0
    assert json.loads(capsys.readouterr().out)["seq"] == 0
    assert main([*base, "--action", "session_end"]) == 0
    capsys.readouterr()

    assert main(["verify", "--db", db, "--anchor", anchor]) == 0
    assert "2 entries verified" in capsys.readouterr().out


def test_cli_record_rejects_bad_payload(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    args = ["record", "--db", db, "--session", "s", "--agent", "a", "--action", "command"]
    assert main([*args, "--payload", "not json"]) == 2
    assert main([*args, "--payload", "[1]"]) == 2


def test_cli_verify_failures(tmp_path, capsys, populated):
    assert main(["verify", "--db", str(tmp_path / "nope.db")]) == 1
    assert "not found" in capsys.readouterr().out

    import sqlite3

    conn = sqlite3.connect(populated)
    conn.execute("DELETE FROM entries WHERE seq = 0")
    conn.commit()
    conn.close()
    assert main(["verify", "--db", str(populated), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_cli_check_stores_flags_for_the_api(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    main(["record", "--db", db, "--session", "s1", "--agent", "a", "--action", "session_start"])
    pair = SAMPLES / "cheating" / "weakened_assertion"
    assert main(["check", str(pair / "before"), str(pair / "after"), "--db", db, "--session", "s1"]) == 1
    flags = create_app(db).test_client().get("/api/sessions/s1/flags").get_json()
    assert [f["rule"] for f in flags] == ["weakened_assertion"]
    assert flags[0]["session_id"] == "s1"


# ---------------------------------------------------------------------------
# git snapshots
# ---------------------------------------------------------------------------

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True,
        env={**__import__("os").environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"},
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    (r / ".gitignore").write_text("ignored.txt\n")
    (r / "a.py").write_text("x = 1\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "init")
    return r


@needs_git
def test_snapshot_does_not_disturb_repo(repo):
    (repo / "a.py").write_text("x = 2\n")  # unstaged edit
    (repo / "new.py").write_text("y = 1\n")  # untracked
    (repo / "ignored.txt").write_text("secret\n")
    git(repo, "add", "a.py")
    head_before, status_before = git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain")
    branches_before = git(repo, "branch", "--list")

    sha = gs.take_snapshot(repo, "before agent")

    assert git(repo, "rev-parse", "HEAD") == head_before
    assert git(repo, "status", "--porcelain") == status_before
    assert git(repo, "branch", "--list") == branches_before
    assert git(repo, "ls-tree", "-r", "--name-only", sha).splitlines() == [".gitignore", "a.py", "new.py"]


@needs_git
def test_snapshot_export_and_list(repo, tmp_path):
    s1 = gs.take_snapshot(repo, "before")
    (repo / "a.py").write_text("x = 99\n")
    s2 = gs.take_snapshot(repo, "after")
    assert s1 != s2

    snaps = gs.list_snapshots(repo)
    assert [(s["sha"], s["label"]) for s in snaps] == [(s1, "before"), (s2, "after")]
    assert snaps[0]["created_at"]

    out = gs.export_snapshot(repo, s1, tmp_path / "out1")
    gs.export_snapshot(repo, s2, tmp_path / "out2")
    assert (out / "a.py").read_text() == "x = 1\n"
    assert (tmp_path / "out2" / "a.py").read_text() == "x = 99\n"


@needs_git
def test_snapshots_feed_the_detector(repo, tmp_path):
    (repo / "test_a.py").write_text("def test_a():\n    assert f() == 1\n")
    before = gs.take_snapshot(repo, "before")
    (repo / "test_a.py").write_text("def test_a():\n    assert True\n")
    after = gs.take_snapshot(repo, "after")
    b, a = gs.export_snapshot(repo, before, tmp_path / "b"), gs.export_snapshot(repo, after, tmp_path / "a")
    assert [f["rule"] for f in compare_paths(b, a)] == ["weakened_assertion"]


@needs_git
def test_snapshot_rejects_option_injection(repo, tmp_path):
    with pytest.raises(ValueError):
        gs.export_snapshot(repo, "--output=evil", tmp_path / "x")


@needs_git
def test_cli_snapshot_commands(repo, tmp_path, capsys):
    db = str(tmp_path / "snap.db")
    assert main(["snapshot", "--repo", str(repo), "take", "start", "--session", "s", "--db", db]) == 0
    sha = capsys.readouterr().out.strip()
    assert main(["snapshot", "--repo", str(repo), "list"]) == 0
    assert sha[:12] in capsys.readouterr().out
    assert main(["snapshot", "--repo", str(repo), "export", sha, str(tmp_path / "exp")]) == 0
    assert (tmp_path / "exp" / "a.py").exists()
    with Ledger(db, readonly=True) as ledger:
        (entry,) = ledger.entries("s")
    assert entry["action"] == "checkpoint" and entry["payload"]["sha"] == sha


def test_snapshot_outside_repo_fails_cleanly(tmp_path, capsys):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    assert main(["snapshot", "--repo", str(tmp_path), "list"]) == 2
