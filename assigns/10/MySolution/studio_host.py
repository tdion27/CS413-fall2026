"""Compose the whole local application.

* ``/api/v1/...``  authentication + the per-user library service (``auth``,
                   ``studio_db``); never touches LAMBDA3
* ``/rpc``         the LAMBDA3 JSON-RPC service from Assign07 (``jsonrpc.py``)
* ``/``, ``/signin``, ``/register``, ``/studio/...``
                   the LAMBDA-studio browser client (``static/``); public pages

The database package knows nothing about the other two; this module is the
only place that joins them, so the browser talks to one origin.
"""

import json
from pathlib import Path

from flask import Response, request, send_from_directory

import jsonrpc  # Assign07 dispatcher (imports lambda_service -> LAMBDA3)
from auth.config import AuthConfig
from auth.service import AuthService
from studio_db.db import Database
from studio_db.errors import MAX_BODY_BYTES
from studio_db.routes import create_app
from studio_db.sqlite_store import SqliteStore

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _http_error(status: int, message: str) -> Response:
    """Transport-level failure on /rpc; deliberately not a JSON-RPC response."""
    return Response(json.dumps({"httpError": message}), status=status,
                    mimetype="application/json")


def create_studio_app(db: Database, config: AuthConfig, *, clock=None):
    """Build the single-process app around an open database."""
    auth = AuthService(db, config, **({"clock": clock} if clock else {}))
    app = create_app(SqliteStore(db, **({"clock": clock} if clock else {})), auth)
    app.extensions["studio_db"] = db
    app.extensions["studio_auth"] = auth

    @app.post("/rpc")
    def rpc():
        if request.content_length is not None and request.content_length > MAX_BODY_BYTES:
            return _http_error(413, "Request body exceeds 1 MiB")
        if request.mimetype != "application/json":
            return _http_error(415, "Content-Type must be application/json")
        outcome = jsonrpc.handle_body(request.get_data())
        if outcome is None:  # notification only
            return Response(status=204)
        # Every JSON-RPC response object, including errors, is HTTP 200.
        return Response(json.dumps(outcome), status=200, mimetype="application/json")

    def page(name):
        return send_from_directory(STATIC_DIR, name, mimetype="text/html")

    @app.get("/")
    def index():
        return page("index.html")

    @app.get("/signin")
    def signin_page():
        return page("signin.html")

    @app.get("/register")
    def register_page():
        return page("register.html")

    @app.get("/studio/<path:name>")
    def studio_asset(name):
        return send_from_directory(STATIC_DIR, name)

    @app.after_request
    def page_headers(response):
        if not request.path.startswith("/api/") and request.path != "/rpc":
            # Same-origin scripts and styles only; no framing; no inline code.
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; img-src 'self'; base-uri 'none'; "
                "form-action 'self'; frame-ancestors 'none'",
            )
            if response.mimetype == "text/html":
                response.headers["Cache-Control"] = "no-store"
        return response

    return app
