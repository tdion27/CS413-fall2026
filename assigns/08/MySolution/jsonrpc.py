"""JSON-RPC 2.0 envelope handling and method dispatch for the N-Queens service.

Independent of HTTP and Flask: it turns a raw request body into a response
object, a list of response objects, or None ("send no response"). The
transport layer (app.py) chooses the HTTP status.

It validates envelopes and parameters, calls a StreamTable, and maps every
outcome to a JSON-RPC result or error. It contains no search logic. The
service exposes only the fixed methods in METHODS: there is no way to name a
function, send source text, or reach any interpreter value from a request.

Envelope rules (validation, notifications, batches, id handling) are carried
over from the Assign07 service.
"""

import json
import logging
import uuid

import streams
from streams import StreamTable, TooManyStreams, UnknownStream

logger = logging.getLogger("queens_rpc")

API_VERSION = "1.0"
MAX_BATCH_SIZE = 50

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
UNKNOWN_STREAM = -32020      # unknown, closed, or expired stream ID
TOO_MANY_STREAMS = -32021    # open-stream cap reached


class RpcError(Exception):
    """An error that becomes a JSON-RPC error object."""

    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _invalid_params(param: str, reason: str, message: str, **extra) -> RpcError:
    return RpcError(
        INVALID_PARAMS,
        f"Invalid params: {message}",
        {"param": param, "reason": reason, **extra},
    )


# --- parameter validation ---------------------------------------------------

def _params_object(params, required: bool) -> dict:
    """Return params as a dict; params must be an object (or omitted if allowed)."""
    if params is None:
        if required:
            raise _invalid_params("params", "missing", "params object is required")
        return {}
    if not isinstance(params, dict):
        raise _invalid_params("params", "wrong_type", "params must be an object")
    return params


def _reject_unknown(params: dict, allowed: tuple[str, ...]) -> None:
    for name in params:
        if name not in allowed:
            raise _invalid_params(name, "unknown_param", f"unknown parameter {name!r}")


def _int_param(params: dict, name: str, low: int, high: int, default=None) -> int:
    if name not in params:
        if default is not None:
            return default
        raise _invalid_params(name, "missing", f"{name} is required")
    value = params[name]
    # bool is an int subclass in Python but not a JSON integer; 8.0 is a float.
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid_params(name, "wrong_type", f"{name} must be an integer")
    if not low <= value <= high:
        raise _invalid_params(
            name, "out_of_range", f"{name} must be between {low} and {high}",
            min=low, max=high,
        )
    return value


def _stream_id_param(params: dict) -> str:
    if "stream_id" not in params:
        raise _invalid_params("stream_id", "missing", "stream_id is required")
    value = params["stream_id"]
    if not isinstance(value, str):
        raise _invalid_params("stream_id", "wrong_type", "stream_id must be a string")
    try:
        well_formed = str(uuid.UUID(value)) == value
    except ValueError:
        well_formed = False
    if not well_formed:
        raise _invalid_params("stream_id", "malformed", "stream_id is not a valid ID")
    return value


# --- response construction --------------------------------------------------

def _success(request_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _failure(request_id, code: int, message: str, data=None) -> dict:
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _invalid_request(reason: str) -> dict:
    # Invalid Request always answers with id null.
    return _failure(None, INVALID_REQUEST, "Invalid Request", {"reason": reason})


def _validate_envelope(request) -> str | None:
    """Return a reason string if request is not a valid call, else None."""
    if not isinstance(request, dict):
        return "request must be an object"
    if request.get("jsonrpc") != "2.0":
        return 'jsonrpc must be "2.0"'
    if not isinstance(request.get("method"), str):
        return "method must be a string"
    if "params" in request and not isinstance(request["params"], (dict, list)):
        return "params must be an object or an array"
    if "id" in request:
        request_id = request["id"]
        if isinstance(request_id, bool) or not isinstance(
            request_id, (str, int, float, type(None))
        ):
            return "id must be a string, number, or null"
    return None


class RpcService:
    """Dispatcher bound to one stream table (so tests can inject their own)."""

    def __init__(self, table: StreamTable | None = None):
        self.table = table if table is not None else StreamTable()
        # method name -> (handler, phase reported in -32603 data)
        self.methods = {
            "service.health": (self._health, None),
            "queens.open": (self._open, "open"),
            "queens.next": (self._next, "next"),
            "queens.close": (self._close, "close"),
        }

    # --- methods ------------------------------------------------------------

    def _health(self, params):
        _reject_unknown(_params_object(params, required=False), ())
        return {"status": "ok", "version": API_VERSION}

    def _open(self, params):
        params = _params_object(params, required=True)
        size = _int_param(params, "size", streams.MIN_SIZE, streams.MAX_SIZE)
        _reject_unknown(params, ("size",))
        try:
            stream_id, size = self.table.open(size)
        except TooManyStreams:
            raise RpcError(
                TOO_MANY_STREAMS, "Too many open streams",
                {"max_streams": self.table.max_streams},
            ) from None
        return {"stream_id": stream_id, "size": size}

    def _next(self, params):
        params = _params_object(params, required=True)
        stream_id = _stream_id_param(params)
        limit = _int_param(params, "limit", streams.MIN_LIMIT, streams.MAX_LIMIT, default=1)
        _reject_unknown(params, ("stream_id", "limit"))
        try:
            events, done = self.table.next(stream_id, limit)
        except UnknownStream:
            raise _unknown_stream(stream_id) from None
        return {"events": events, "done": done}

    def _close(self, params):
        params = _params_object(params, required=True)
        stream_id = _stream_id_param(params)
        _reject_unknown(params, ("stream_id",))
        try:
            self.table.close(stream_id)
        except UnknownStream:
            raise _unknown_stream(stream_id) from None
        return {"closed": True}

    # --- request handling ---------------------------------------------------

    def handle_request(self, request) -> dict | None:
        """Handle one request object; return its response, or None for a
        valid notification."""
        reason = _validate_envelope(request)
        if reason is not None:
            return _invalid_request(reason)

        is_notification = "id" not in request
        request_id = request.get("id")
        method = request["method"]

        try:
            entry = self.methods.get(method)
            if entry is None:
                raise RpcError(METHOD_NOT_FOUND, "Method not found", {"method": method})
            handler, phase = entry
            try:
                result = handler(request.get("params"))
            except RpcError:
                raise
            except Exception:
                # Details go to the server log only, never to the client.
                logger.exception("internal error while handling %r", method)
                raise RpcError(
                    INTERNAL_ERROR, "Internal error",
                    {"phase": phase} if phase else None,
                ) from None
            response = _success(request_id, result)
        except RpcError as error:
            response = _failure(request_id, error.code, error.message, error.data)

        return None if is_notification else response

    def handle_payload(self, payload):
        """Handle a decoded JSON value. Returns a response dict, a list of
        response dicts, or None when no response must be sent.

        Batch members run sequentially in array order, so stream state advances
        between members of one batch. Each member succeeds or fails alone."""
        if isinstance(payload, list):
            if not payload:
                return _invalid_request("empty batch")
            if len(payload) > MAX_BATCH_SIZE:
                return _invalid_request("batch_too_large")
            responses = []
            for item in payload:
                if not isinstance(item, dict):
                    responses.append(_invalid_request("batch member must be an object"))
                    continue
                response = self.handle_request(item)
                if response is not None:
                    responses.append(response)
            return responses or None
        return self.handle_request(payload)

    def handle_body(self, body: bytes | str):
        """Handle a raw request body (see handle_payload for the return value)."""
        try:
            payload = json.loads(body, parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            return _failure(None, PARSE_ERROR, "Parse error")
        return self.handle_payload(payload)


def _unknown_stream(stream_id: str) -> RpcError:
    return RpcError(
        UNKNOWN_STREAM, "Unknown, closed, or expired stream", {"stream_id": stream_id}
    )


def _reject_constant(name):
    raise ValueError(f"invalid JSON constant {name}")
