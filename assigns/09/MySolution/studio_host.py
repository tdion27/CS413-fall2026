"""Compose the whole local application.

* ``/api/v1/...``  the database service (``studio_db``); never touches LAMBDA3
* ``/rpc``         the LAMBDA3 JSON-RPC service from Assign07 (``jsonrpc.py``)
* ``/``            the LAMBDA-studio browser client (``static/``)

The database package knows nothing about the other two; this module is the
only place that joins them, so the browser talks to one origin.
"""

import json
from pathlib import Path

from flask import Response, request, send_from_directory

import jsonrpc  # Assign07 dispatcher (imports lambda_service -> LAMBDA3)
from studio_db.errors import MAX_BODY_BYTES
from studio_db.routes import create_app

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _http_error(status: int, message: str) -> Response:
    """Transport-level failure on /rpc; deliberately not a JSON-RPC response."""
    return Response(json.dumps({"httpError": message}), status=status,
                    mimetype="application/json")


def create_studio_app(store=None):
    app = create_app(store)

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

    @app.get("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html")

    @app.get("/static/<path:name>")
    def static_file(name):
        return send_from_directory(STATIC_DIR, name)

    return app
