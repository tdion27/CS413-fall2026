"""Flask transport for the N-Queens JSON-RPC service.

This layer only deals with HTTP: the single POST /rpc route, media-type and
body-size checks, mapping the dispatcher's outcome to a status code, and
serving the static browser client. Everything JSON-RPC lives in jsonrpc.py;
the search lives in queens.lam / solver.py.

Run:  python app.py [--host 127.0.0.1] [--port 8000]
Then open http://127.0.0.1:8000/
"""

import argparse
import json
import logging
from pathlib import Path

from flask import Flask, Response, request, send_from_directory

import jsonrpc
from streams import DEFAULT_MAX_STREAMS, DEFAULT_TTL_SECONDS, StreamTable

MAX_BODY_BYTES = 1024 * 1024  # 1 MiB; larger bodies get HTTP 413
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _json_response(payload, status: int) -> Response:
    # json.dumps (not jsonify) keeps the member order jsonrpc, id, result/error.
    return Response(json.dumps(payload), status=status, mimetype="application/json")


def _http_error(status: int, message: str, headers: dict | None = None) -> Response:
    """Transport-level failure. Deliberately not a JSON-RPC response."""
    response = _json_response({"httpError": message}, status)
    for name, value in (headers or {}).items():
        response.headers[name] = value
    return response


def create_app(table: StreamTable | None = None) -> Flask:
    """Build the app. Each app has its own stream table (process-local state)."""
    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    service = jsonrpc.RpcService(table)
    app.config["RPC_SERVICE"] = service

    @app.post("/rpc")
    def rpc():
        if request.mimetype != "application/json":
            return _http_error(415, "Content-Type must be application/json")
        outcome = service.handle_body(request.get_data())
        if outcome is None:  # notification(s) only: no response body
            return Response(status=204)
        # Every JSON-RPC response object, including errors, is HTTP 200.
        return _json_response(outcome, 200)

    @app.get("/")
    def index():
        if not (STATIC_DIR / "index.html").is_file():
            return _http_error(404, "Not found")
        return send_from_directory(STATIC_DIR, "index.html")

    @app.errorhandler(404)
    def not_found(_error):
        return _http_error(404, "Not found; endpoints are POST /rpc, GET / and /static/*")

    @app.errorhandler(405)
    def method_not_allowed(error):
        methods = set(error.valid_methods or ["POST"]) - {"OPTIONS"}
        allowed = ", ".join(sorted(methods))
        return _http_error(405, f"Method not allowed; use {allowed}", {"Allow": allowed})

    @app.errorhandler(413)
    def too_large(_error):
        return _http_error(413, f"Request body exceeds {MAX_BODY_BYTES} bytes")

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="N-Queens JSON-RPC service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--ttl", type=float, default=DEFAULT_TTL_SECONDS,
                        help="seconds of inactivity before a stream expires")
    parser.add_argument("--max-streams", type=int, default=DEFAULT_MAX_STREAMS)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    app = create_app(StreamTable(ttl=args.ttl, max_streams=args.max_streams))
    # Local development server only; no debugger or reloader.
    app.run(host=args.host, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
