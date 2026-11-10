"""JSON-RPC 2.0 envelope handling and method dispatch.

This module is independent of HTTP and Flask: it turns a raw request body
into either a response object, a list of response objects, or None (meaning
"send no response"). The transport layer decides the HTTP status.

It validates envelopes and parameters, dispatches to lambda_service, and maps
every outcome to a JSON-RPC result or error. It contains no LAMBDA3 logic.
See RPC.md for the contract.
"""

import json
import logging

import lambda_service

logger = logging.getLogger("lambda_rpc")

API_VERSION = "1.0"
MAX_SOURCE_BYTES = 65_536
MAX_BATCH_SIZE = 50

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
LAMBDA_SYNTAX_ERROR = -32010
LAMBDA_TYPE_ERROR = -32011
EXECUTION_TIMEOUT = -32012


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


def _source_param(params: dict) -> str:
    if "source" not in params:
        raise _invalid_params("source", "missing", "source is required")
    source = params["source"]
    if not isinstance(source, str):
        raise _invalid_params("source", "wrong_type", "source must be a string")
    if not source.strip():
        raise _invalid_params("source", "blank", "source must not be blank")
    size = len(source.encode("utf-8", errors="surrogatepass"))
    if size > MAX_SOURCE_BYTES:
        raise _invalid_params(
            "source", "source_too_large",
            f"source must be at most {MAX_SOURCE_BYTES} bytes",
            maxBytes=MAX_SOURCE_BYTES, actualBytes=size,
        )
    return source


def _target_param(params: dict) -> str:
    if "target" not in params:
        raise _invalid_params("target", "missing", "target is required")
    target = params["target"]
    if not isinstance(target, str):
        raise _invalid_params("target", "wrong_type", "target must be a string")
    if target not in lambda_service.COMPILE_TARGETS:
        raise _invalid_params(
            "target", "unsupported", 'target must be "python" or "javascript"'
        )
    return target


# --- methods ----------------------------------------------------------------

def _health(params):
    _reject_unknown(_params_object(params, required=False), ())
    return {"status": "ok", "version": API_VERSION}


def _typecheck(params):
    params = _params_object(params, required=True)
    source = _source_param(params)
    _reject_unknown(params, ("source",))
    return lambda_service.typecheck(source)


def _interpret(params):
    params = _params_object(params, required=True)
    source = _source_param(params)
    _reject_unknown(params, ("source",))
    return lambda_service.interpret(source)


def _compile(params):
    params = _params_object(params, required=True)
    source = _source_param(params)
    target = _target_param(params)
    _reject_unknown(params, ("source", "target"))
    return lambda_service.compile_source(source, target)


# method name -> (handler, phase reported in -32603 data, or None)
METHODS = {
    "service.health": (_health, None),
    "lambda.typecheck": (_typecheck, "typecheck"),
    "lambda.interpret": (_interpret, "interpret"),
    "lambda.compile": (_compile, "compile"),
}


# --- response construction --------------------------------------------------

def _success(request_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _failure(request_id, code: int, message: str, data=None) -> dict:
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _invalid_request(reason: str) -> dict:
    # Invalid Request always answers with id null (RPC.md section 2).
    return _failure(None, INVALID_REQUEST, "Invalid Request", {"reason": reason})


def _language_error(error: lambda_service.LambdaServiceError) -> RpcError:
    if isinstance(error, lambda_service.LambdaSyntaxFailure):
        data = {"detail": error.detail}
        if error.line is not None:
            data = {"line": error.line, "column": error.column, **data}
        return RpcError(
            LAMBDA_SYNTAX_ERROR, f"LAMBDA syntax error: {error.detail}", data
        )
    if isinstance(error, lambda_service.LambdaTypeFailure):
        return RpcError(
            LAMBDA_TYPE_ERROR,
            f"LAMBDA type error: {error.detail}",
            {"detail": error.detail},
        )
    if isinstance(error, lambda_service.ExecutionTimeout):
        seconds = error.timeout_seconds
        return RpcError(
            EXECUTION_TIMEOUT,
            f"Execution timed out after {seconds:g} seconds",
            {"timeoutSeconds": seconds},
        )
    logger.error("unmapped language service error: %r", error)
    return RpcError(INTERNAL_ERROR, "Internal error")


# --- request handling -------------------------------------------------------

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
        # bool is an int subclass in Python but not a JSON-RPC id.
        if isinstance(request_id, bool) or not isinstance(
            request_id, (str, int, float, type(None))
        ):
            return "id must be a string, number, or null"
    return None


def handle_request(request) -> dict | None:
    """Handle one request object; return its response, or None for a
    valid notification."""
    reason = _validate_envelope(request)
    if reason is not None:
        return _invalid_request(reason)

    is_notification = "id" not in request
    request_id = request.get("id")
    method = request["method"]

    try:
        entry = METHODS.get(method)
        if entry is None:
            raise RpcError(METHOD_NOT_FOUND, "Method not found", {"method": method})
        handler, phase = entry
        try:
            result = handler(request.get("params"))
        except lambda_service.LambdaServiceError as error:
            raise _language_error(error) from None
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


def handle_payload(payload):
    """Handle a decoded JSON value. Returns a response dict, a list of response
    dicts, or None when no response must be sent."""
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
            response = handle_request(item)
            if response is not None:
                responses.append(response)
        return responses or None
    return handle_request(payload)


def _reject_constant(name):
    raise ValueError(f"invalid JSON constant {name}")


def handle_body(body: bytes | str):
    """Handle a raw request body (see handle_payload for the return value)."""
    try:
        payload = json.loads(body, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return _failure(None, PARSE_ERROR, "Parse error")
    return handle_payload(payload)
