"""Flask application factory."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from flask import Flask, jsonify

from blackbox.recorder.ledger import Ledger
from blackbox.recorder.verify import verify_ledger


def create_app(db_path: str | Path = "blackbox.db", anchor_path: str | Path | None = None) -> Flask:
    """Create and configure the Flask app.

    The API is read-only: it opens the ledger in read-only mode on every
    request, so serving the dashboard can never alter the record.

    Endpoints:
        GET /api/health                 liveness check
        GET /api/sessions               list recorded agent sessions
        GET /api/sessions/<id>/entries  ledger entries for a session
        GET /api/sessions/<id>/flags    red flags for a session
        GET /api/verify                 ledger integrity status
    """
    app = Flask(__name__)
    app.config["BLACKBOX_DB"] = str(db_path)
    app.config["BLACKBOX_ANCHOR"] = str(anchor_path) if anchor_path else None

    @contextmanager
    def open_ledger() -> Iterator[Ledger | None]:
        """Yield a read-only Ledger, or None if the database does not exist yet."""
        try:
            ledger = Ledger(app.config["BLACKBOX_DB"], readonly=True)
        except FileNotFoundError:
            yield None
            return
        try:
            yield ledger
        finally:
            ledger.close()

    @app.errorhandler(sqlite3.DatabaseError)
    def bad_database(exc):
        return jsonify(error=f"database error: {exc}"), 500

    @app.get("/api/health")
    def health():
        return jsonify(status="ok")

    @app.get("/api/sessions")
    def sessions():
        with open_ledger() as ledger:
            return jsonify(ledger.sessions() if ledger else [])

    @app.get("/api/sessions/<session_id>/entries")
    def session_entries(session_id: str):
        with open_ledger() as ledger:
            entries = list(ledger.entries(session_id)) if ledger else []
        if not entries:
            return jsonify(error=f"unknown session: {session_id}"), 404
        return jsonify(entries)

    @app.get("/api/sessions/<session_id>/flags")
    def session_flags(session_id: str):
        with open_ledger() as ledger:
            if ledger is None:
                return jsonify(error=f"unknown session: {session_id}"), 404
            known = any(True for _ in ledger.entries(session_id))
            flags = ledger.flags(session_id)
        if not known and not flags:
            return jsonify(error=f"unknown session: {session_id}"), 404
        return jsonify(flags)

    @app.get("/api/verify")
    def verify():
        result = verify_ledger(app.config["BLACKBOX_DB"], app.config["BLACKBOX_ANCHOR"])
        return jsonify(result.to_dict())

    return app
