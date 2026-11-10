"""Flask transport for the LAMBDA3 JSON-RPC service.

This layer only deals with HTTP: the single POST /rpc route, media-type and
body-size checks, and mapping the dispatcher's outcome to a status code.
Everything JSON-RPC lives in jsonrpc.py; everything LAMBDA3 in
lambda_service.py.

Run:  python app.py [--host 127.0.0.1] [--port 8000]
"""

import argparse
import json
import logging

from flask import Flask, Response, request

import jsonrpc

MAX_BODY_BYTES = 1024 * 1024  # 1 MiB; larger bodies get HTTP 413


def _json_response(payload, status: int) -> Response:
    # json.dumps (not jsonify) keeps the member order jsonrpc, id, result/error.
    return Response(json.dumps(payload), status=status, mimetype="application/json")


def _http_error(status: int, message: str, headers: dict | None = None) -> Response:
    """Transport-level failure. Deliberately not a JSON-RPC response."""
    response = _json_response({"httpError": message}, status)
    for name, value in (headers or {}).items():
        response.headers[name] = value
    return response


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES

    @app.post("/rpc")
    def rpc():
        if request.mimetype != "application/json":
            return _http_error(415, "Content-Type must be application/json")
        outcome = jsonrpc.handle_body(request.get_data())
        if outcome is None:  # notification(s) only: no response body
            return Response(status=204)
        # Every JSON-RPC response object, including errors, is HTTP 200.
        return _json_response(outcome, 200)

    @app.errorhandler(404)
    def not_found(_error):
        return _http_error(404, "Not found; the only endpoint is POST /rpc")

    @app.errorhandler(405)
    def method_not_allowed(_error):
        return _http_error(405, "Method not allowed; use POST", {"Allow": "POST"})

    @app.errorhandler(413)
    def too_large(_error):
        return _http_error(413, f"Request body exceeds {MAX_BODY_BYTES} bytes")

    return app


app = create_app()


def main() -> None:
    parser = argparse.ArgumentParser(description="LAMBDA3 JSON-RPC service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    # Local development server only; no debugger or reloader.
    app.run(host=args.host, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
