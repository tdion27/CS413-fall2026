"""Small HTTP helpers shared by the library routes and the auth routes."""

import json

from flask import Response, request

from .errors import MAX_BODY_BYTES, ApiError, invalid


def json_response(payload, status=200, headers=None):
    response = Response(json.dumps(payload), status=status, mimetype="application/json")
    for name, value in (headers or {}).items():
        response.headers[name] = value
    return response


def error_response(status, code, message, headers=None):
    return json_response({"error": {"code": code, "message": message}}, status, headers)


def decode_json_body():
    """Transport checks, then the decoded body (any JSON value).

    413 and 415 are decided before the body is parsed; invalid JSON is 400.
    """
    if request.content_length is not None and request.content_length > MAX_BODY_BYTES:
        raise ApiError(413, "invalid_request", "Request body is larger than 1 MiB")
    if request.mimetype != "application/json":
        raise ApiError(415, "invalid_request", "Content-Type must be application/json")
    raw = request.get_data()  # MAX_CONTENT_LENGTH also guards chunked bodies

    def reject_constant(name):
        raise ValueError(name)

    try:
        return json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise invalid("Request body is not valid JSON") from None
