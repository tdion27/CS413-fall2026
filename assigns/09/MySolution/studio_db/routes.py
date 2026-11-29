"""HTTP layer only: routing, body decoding, status codes, headers, errors.

No business rules here; each handler decodes the request, calls the
``Service``, and renders the result.
"""

import json
import logging

from flask import Flask, Response, request
from werkzeug.exceptions import HTTPException

from . import validation
from .errors import MAX_BODY_BYTES, ApiError, invalid
from .memory_store import InMemoryStore
from .service import Service

API_VERSION = "1.0"
PREFIX = "/api/v1"
log = logging.getLogger("studio_db")


def _json(payload, status=200, headers=None):
    response = Response(
        json.dumps(payload), status=status, mimetype="application/json"
    )
    for name, value in (headers or {}).items():
        response.headers[name] = value
    return response


def _etag(record):
    return {"ETag": f'"{record["revision"]}"'}


def _error(status, code, message, headers=None):
    return _json({"error": {"code": code, "message": message}}, status, headers)


def _decode_json_body():
    """Transport checks, then the decoded body (any JSON value).

    413 and 415 are decided before the body is parsed; invalid JSON is 400.
    """
    if request.content_length is not None and request.content_length > MAX_BODY_BYTES:
        raise ApiError(413, "invalid_request", "Request body is larger than 1 MiB")
    if request.mimetype != "application/json":
        raise ApiError(
            415, "invalid_request", "Content-Type must be application/json"
        )
    raw = request.get_data()  # MAX_CONTENT_LENGTH also guards chunked bodies

    def reject_constant(name):
        raise ValueError(name)

    try:
        return json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise invalid("Request body is not valid JSON") from None


def create_app(store=None) -> Flask:
    service = Service(store if store is not None else InMemoryStore())
    app = Flask(__name__, static_folder=None)  # the API serves no static files
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    app.json.sort_keys = False

    def program_reply(record, status=200):
        headers = _etag(record)
        if status == 201:
            headers["Location"] = f"{PREFIX}/programs/{record['id']}"
        return _json({"program": record}, status, headers)

    def collection_reply(record, status=200, location=False):
        headers = _etag(record)
        if location:
            headers["Location"] = f"{PREFIX}/collections/{record['id']}"
        return _json({"collection": record}, status, headers)

    def page_reply(page, next_cursor):
        return _json({"items": page, "next_cursor": next_cursor})

    def paging():
        return validation.parse_limit(request.args.get("limit")), request.args.get(
            "cursor"
        )

    if_match = lambda: request.headers.get("If-Match")  # noqa: E731

    # ---- health ---------------------------------------------------------

    @app.get(f"{PREFIX}/health")
    def health():
        return _json({"status": "ok", "version": API_VERSION})

    # ---- programs -------------------------------------------------------

    @app.post(f"{PREFIX}/programs")
    def create_program():
        return program_reply(service.create_program(_decode_json_body()), 201)

    @app.get(f"{PREFIX}/programs")
    def list_programs():
        return page_reply(*service.list_programs(*paging()))

    @app.get(f"{PREFIX}/programs/<program_id>")
    def get_program(program_id):
        return program_reply(service.get_program(program_id))

    @app.put(f"{PREFIX}/programs/<program_id>")
    def update_program(program_id):
        body = _decode_json_body()
        return program_reply(service.update_program(program_id, if_match(), body))

    @app.delete(f"{PREFIX}/programs/<program_id>")
    def delete_program(program_id):
        service.delete_program(program_id, if_match())
        return Response(status=204)

    # ---- collections ----------------------------------------------------

    @app.post(f"{PREFIX}/collections")
    def create_collection():
        record = service.create_collection(_decode_json_body())
        return collection_reply(record, 201, location=True)

    @app.get(f"{PREFIX}/collections")
    def list_collections():
        return page_reply(*service.list_collections(*paging()))

    @app.get(f"{PREFIX}/collections/<collection_id>")
    def get_collection(collection_id):
        return collection_reply(service.get_collection(collection_id))

    @app.put(f"{PREFIX}/collections/<collection_id>")
    def update_collection(collection_id):
        body = _decode_json_body()
        return collection_reply(
            service.update_collection(collection_id, if_match(), body)
        )

    @app.delete(f"{PREFIX}/collections/<collection_id>")
    def delete_collection(collection_id):
        service.delete_collection(collection_id, if_match())
        return Response(status=204)

    # ---- cases ----------------------------------------------------------

    @app.post(f"{PREFIX}/collections/<collection_id>/cases")
    def add_case(collection_id):
        body = _decode_json_body()
        return collection_reply(service.add_case(collection_id, if_match(), body), 201)

    @app.put(f"{PREFIX}/collections/<collection_id>/cases/<case_id>")
    def update_case(collection_id, case_id):
        body = _decode_json_body()
        return collection_reply(
            service.update_case(collection_id, case_id, if_match(), body)
        )

    @app.delete(f"{PREFIX}/collections/<collection_id>/cases/<case_id>")
    def delete_case(collection_id, case_id):
        return collection_reply(service.delete_case(collection_id, case_id, if_match()))

    # ---- errors ---------------------------------------------------------

    @app.errorhandler(ApiError)
    def api_error(err):
        return _json(err.to_body(), err.status)

    @app.errorhandler(HTTPException)
    def http_error(err):
        status = err.code or 500
        if status == 404:
            return _error(404, "record_not_found", "No such route or record")
        if status == 405:
            allow = ", ".join(sorted(err.valid_methods or []))
            return _error(
                405,
                "method_not_allowed",
                "Method not allowed for this route",
                {"Allow": allow} if allow else None,
            )
        if status in (413, 415):
            message = (
                "Request body is larger than 1 MiB"
                if status == 413
                else "Content-Type must be application/json"
            )
            return _error(status, "invalid_request", message)
        if status < 500:
            return _error(status, "invalid_request", "The request is invalid")
        return _error(500, "internal_error", "Unexpected server error")

    @app.errorhandler(Exception)
    def unexpected(err):
        log.exception("unexpected failure: %s", err)  # details stay in the log
        return _error(500, "internal_error", "Unexpected server error")

    app.extensions["studio_service"] = service
    return app
