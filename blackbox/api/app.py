"""Flask application factory.

Owner: person B.
"""

from __future__ import annotations

from flask import Flask, jsonify


def create_app(db_path: str = "blackbox.db") -> Flask:
    """Create and configure the Flask app.

    Endpoints:
        GET /api/health                 liveness check (placeholder, works)
        GET /api/sessions               list recorded agent sessions (TODO)
        GET /api/sessions/<id>/entries  ledger entries for a session (TODO)
        GET /api/sessions/<id>/flags    red flags for a session (TODO)
        GET /api/verify                 ledger integrity status (TODO)
    """
    app = Flask(__name__)
    app.config["BLACKBOX_DB"] = db_path

    @app.get("/api/health")
    def health():
        return jsonify(status="ok")

    # TODO(B): add the remaining endpoints listed above.

    return app
