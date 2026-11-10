"""HTTP-level tests for the LAMBDA3 JSON-RPC service.

Requests go through Flask's test client to POST /rpc, so both the HTTP
transport (status codes, bodies) and the JSON-RPC envelope are asserted.
Successful type-check / interpret / compile tests call the real LAMBDA3.
Test doubles (monkeypatch) are used only to inject failures and to check the
dispatch boundary.

Run from assigns/07:  python -m pytest MySolution/tests -v
"""

import json
import logging

import pytest

import jsonrpc
import lambda_service
from app import create_app

FACTORIAL = (
    "let fact : sint -> sint =\n"
    "  fix fact(n: sint): sint =>\n"
    "    if n <= 1 then 1 else n * fact(n - 1)\n"
    "in fact(6) end"
)
HEALTH = {"status": "ok", "version": "1.0"}


@pytest.fixture
def client():
    return create_app().test_client()


def request(method, params=..., id=1):
    body = {"jsonrpc": "2.0", "method": method, "id": id}
    if params is not ...:
        body["params"] = params
    return body


def post(client, payload):
    """POST a JSON payload; return (HTTP status, decoded JSON or None)."""
    return post_raw(client, json.dumps(payload).encode())


def post_raw(client, data, content_type="application/json"):
    response = client.post("/rpc", data=data, content_type=content_type)
    body = response.get_data()
    return response.status_code, (json.loads(body) if body else None), response


def rpc(client, method, params=..., id=1):
    status, body, _ = post(client, request(method, params, id))
    return status, body


def ok(client, method, params, id=1):
    status, body = rpc(client, method, params, id)
    assert status == 200
    assert body["jsonrpc"] == "2.0"
    assert body["id"] == id
    assert "result" in body and "error" not in body
    return body["result"]


def err(client, method, params, code, id=1):
    status, body = rpc(client, method, params, id)
    assert status == 200  # RPC errors are HTTP 200
    assert body["jsonrpc"] == "2.0"
    assert body["id"] == id
    assert "error" in body and "result" not in body
    assert isinstance(body["error"]["code"], int)
    assert isinstance(body["error"]["message"], str)
    assert body["error"]["code"] == code
    return body["error"]


# --- 1. health ---------------------------------------------------------------

@pytest.mark.parametrize("request_id", ["health-1", 7, 1.5, None, "ünï"])
def test_health_returns_status_and_version_and_preserves_id(client, request_id):
    assert ok(client, "service.health", {}, request_id) == HEALTH


def test_health_accepts_omitted_params(client):
    status, body = rpc(client, "service.health")
    assert status == 200 and body["result"] == HEALTH


# --- 2. type-checking --------------------------------------------------------

@pytest.mark.parametrize("source, expected", [
    ("1 + 2", "sint"),
    ("true", "bool"),
    ("(1, true)", "(sint, bool)"),
    ("lam (x: sint) => x + 1", "sint -> sint"),
    ("list_cons(1, list_nil())", "List[sint]"),
    (FACTORIAL, "sint"),
])
def test_typecheck_valid_programs(client, source, expected):
    assert ok(client, "lambda.typecheck", {"source": source}) == {"type": expected}


# --- 3. interpretation -------------------------------------------------------

@pytest.mark.parametrize("source, type_, value", [
    ("20 + 22", "sint", "42"),
    (FACTORIAL, "sint", "720"),
    ("(1, true)", "(sint, bool)", "(1, true)"),
    ("list_cons(1, list_cons(2, list_nil()))", "List[sint]", "[1, 2]"),
    ("a1sz_make_ncpy(3, 0)", "A1sz[sint]", "[0, 0, 0]"),
    ("if 1 < 2 then true else false", "bool", "true"),
])
def test_interpret_arithmetic_factorial_tuple_collection(client, source, type_, value):
    assert ok(client, "lambda.interpret", {"source": source}) == {
        "type": type_, "value": value,
    }


def test_interpret_print_output_is_discarded(client):
    result = ok(client, "lambda.interpret", {"source": "print(1)"})
    assert result == {"type": "unit", "value": "()"}


# --- 4. compilation ----------------------------------------------------------

@pytest.mark.parametrize("target", ["python", "javascript"])
def test_compile_returns_code_and_target(client, target):
    result = ok(client, "lambda.compile", {"source": "1 + 2", "target": target})
    assert result["target"] == target
    assert isinstance(result["code"], str) and result["code"].strip()
    assert set(result) == {"target", "code"}


def test_compile_returns_generated_code_unchanged(client):
    import lambda3 as L
    expression, _ = L.d0exp_parse_and_typecheck(FACTORIAL)
    python = ok(client, "lambda.compile", {"source": FACTORIAL, "target": "python"})
    js = ok(client, "lambda.compile", {"source": FACTORIAL, "target": "javascript"})
    assert python["code"] == L.d0exp_compile(expression)
    assert js["code"] == L.d0exp_compile_js(expression)


def test_compile_does_not_execute_generated_code(client):
    # Division by zero would raise if the generated program were run;
    # compilation must succeed and return text only.
    result = ok(client, "lambda.compile", {"source": "1 / 0", "target": "python"})
    assert "_lambda_main" in result["code"]


# --- 5. syntax vs type errors ------------------------------------------------

def test_syntax_error_code_and_position(client):
    error = err(client, "lambda.typecheck", {"source": "if then"}, -32010, id="s")
    assert error["data"] == {"line": 1, "column": 4, "detail": "Expected an expression"}
    assert "syntax" in error["message"].lower()


def test_type_error_code_and_detail(client):
    error = err(client, "lambda.typecheck", {"source": "1 + true"}, -32011, id="t")
    assert error["data"]["detail"] == "+: expected bool, got sint"


def test_syntax_and_type_errors_have_distinct_codes(client):
    syntax = err(client, "lambda.typecheck", {"source": "(1,"}, -32010)
    type_error = err(client, "lambda.typecheck", {"source": "1 + true"}, -32011)
    assert syntax["code"] != type_error["code"]


def test_syntax_error_is_not_a_json_rpc_parse_error(client):
    # Valid JSON carrying invalid LAMBDA is -32010, never -32700.
    _, body = rpc(client, "lambda.interpret", {"source": "let in end"})
    assert body["error"]["code"] == -32010


@pytest.mark.parametrize("method, extra", [
    ("lambda.typecheck", {}),
    ("lambda.interpret", {}),
    ("lambda.compile", {"target": "python"}),
])
def test_all_source_methods_report_language_errors(client, method, extra):
    err(client, method, {"source": "if then", **extra}, -32010)
    err(client, method, {"source": "1 + true", **extra}, -32011)


# --- 6. envelope and parameter validation ------------------------------------

def test_malformed_json_returns_parse_error(client):
    status, body, _ = post_raw(client, b'{"jsonrpc":')
    assert status == 200
    assert body == {
        "jsonrpc": "2.0", "id": None,
        "error": {"code": -32700, "message": "Parse error"},
    }


@pytest.mark.parametrize("raw", [b"", b"not json", b"\xff\xfe", b'{"id": NaN}'])
def test_other_unparseable_bodies_are_parse_errors(client, raw):
    status, body, _ = post_raw(client, raw)
    assert status == 200
    assert body["error"]["code"] == -32700 and body["id"] is None


@pytest.mark.parametrize("payload", [
    {"jsonrpc": "1.0", "method": "service.health", "id": 1},
    {"method": "service.health", "id": 1},
    {"jsonrpc": "2.0", "id": 1},
    {"jsonrpc": "2.0", "method": 5, "id": 1},
    {"jsonrpc": "2.0", "method": "service.health", "id": True},
    {"jsonrpc": "2.0", "method": "service.health", "id": {"a": 1}},
    {"jsonrpc": "2.0", "method": "service.health", "id": [1]},
    {"jsonrpc": "2.0", "method": "service.health", "params": "x", "id": 1},
    5,
    "text",
    None,
])
def test_invalid_envelopes_get_invalid_request_with_null_id(client, payload):
    status, body = post(client, payload)[:2]
    assert status == 200
    assert body["id"] is None
    assert body["error"]["code"] == -32600
    assert "result" not in body


def test_unknown_method(client):
    error = err(client, "does.not.exist", {}, -32601, id="unknown")
    assert error["data"] == {"method": "does.not.exist"}


def test_method_names_are_case_sensitive(client):
    err(client, "Service.Health", {}, -32601)


@pytest.mark.parametrize("params, reason", [
    (..., "missing"),          # omitted: valid request, invalid params
    ([], "wrong_type"),        # arrays are structured but not accepted here
    (["1 + 2"], "wrong_type"),
])
def test_absent_or_array_params_are_invalid_params(client, params, reason):
    error = err(client, "lambda.typecheck", params, -32602)
    assert error["data"] == {"param": "params", "reason": reason}


@pytest.mark.parametrize("params", [None, "1 + 2", 5, True])
def test_non_structured_params_are_an_invalid_request(client, params):
    # JSON-RPC: params, when present, must be an object or array.
    status, body = rpc(client, "lambda.typecheck", params)
    assert status == 200
    assert body["id"] is None and body["error"]["code"] == -32600


@pytest.mark.parametrize("source, reason", [
    (..., "missing"),
    (12, "wrong_type"),
    (None, "wrong_type"),
    (["1"], "wrong_type"),
    ("", "blank"),
    ("   \n\t ", "blank"),
])
@pytest.mark.parametrize("method", ["lambda.typecheck", "lambda.interpret"])
def test_invalid_source_param(client, method, source, reason):
    params = {} if source is ... else {"source": source}
    error = err(client, method, params, -32602, id="p")
    assert error["data"] == {"param": "source", "reason": reason}


@pytest.mark.parametrize("target, reason", [
    (..., "missing"), (3, "wrong_type"), ("ruby", "unsupported"), ("Python", "unsupported"),
])
def test_invalid_compile_target(client, target, reason):
    params = {"source": "1 + 2"}
    if target is not ...:
        params["target"] = target
    error = err(client, "lambda.compile", params, -32602)
    assert error["data"] == {"param": "target", "reason": reason}


def test_unknown_params_are_rejected(client):
    error = err(client, "lambda.typecheck", {"source": "1", "extra": 1}, -32602)
    assert error["data"] == {"param": "extra", "reason": "unknown_param"}
    err(client, "service.health", {"anything": 1}, -32602)


def test_oversized_source_is_rejected(client):
    limit = jsonrpc.MAX_SOURCE_BYTES
    error = err(client, "lambda.typecheck", {"source": "1" * (limit + 1)}, -32602)
    assert error["data"] == {
        "param": "source", "reason": "source_too_large",
        "maxBytes": limit, "actualBytes": limit + 1,
    }


def test_source_at_the_limit_is_accepted(client):
    source = "1" + " " * (jsonrpc.MAX_SOURCE_BYTES - 1)
    assert ok(client, "lambda.typecheck", {"source": source}) == {"type": "sint"}


def test_source_limit_counts_bytes_not_characters(client):
    source = "é" * (jsonrpc.MAX_SOURCE_BYTES // 2 + 1)  # few characters, too many bytes
    error = err(client, "lambda.typecheck", {"source": source}, -32602)
    assert error["data"]["reason"] == "source_too_large"


# --- HTTP transport failures (not JSON-RPC responses) ------------------------

def test_wrong_media_type_is_415(client):
    status, body, _ = post_raw(client, b"{}", content_type="text/plain")
    assert status == 415
    assert "jsonrpc" not in body


def test_json_media_type_with_charset_is_accepted(client):
    payload = json.dumps(request("service.health", {})).encode()
    status, body, _ = post_raw(client, payload, "application/json; charset=utf-8")
    assert status == 200 and body["result"] == HEALTH


def test_get_is_405_with_allow_header(client):
    response = client.get("/rpc")
    assert response.status_code == 405
    assert response.headers["Allow"] == "POST"


def test_other_paths_are_404(client):
    for path in ("/", "/health", "/rpc/lambda.typecheck", "/typecheck"):
        assert client.post(path, json={"source": "1"}).status_code == 404


def test_oversized_http_body_is_413(client):
    status, body, _ = post_raw(client, b" " * (1024 * 1024 + 1))
    assert status == 413
    assert "jsonrpc" not in body


# --- 7. function results -----------------------------------------------------

@pytest.mark.parametrize("source, shown", [
    ("let f : sint -> sint = lam (x: sint) => x in f end", "<lam>"),
    ("let f : sint -> sint = fix f(n: sint): sint => n in f end", "<fix>"),
])
def test_function_result_is_formatted_without_closure_internals(client, source, shown):
    result = ok(client, "lambda.interpret", {"source": source})
    assert result == {"type": "sint -> sint", "value": shown}
    text = json.dumps(result).lower()
    for leaked in ("environment", "closure", "d0v", "env", "0x"):
        assert leaked not in text


# --- 8. injected failures and timeouts ---------------------------------------

SECRET = "Traceback (most recent call last): File '/Users/secret/path.py' boom"


def assert_clean_internal_error(status, body, expected_id, phase):
    assert status == 200
    assert body["id"] == expected_id
    assert body["error"]["code"] == -32603
    assert body["error"]["data"] == {"phase": phase}
    text = json.dumps(body)
    for leaked in ("Traceback", "secret", "/Users", ".py", "RuntimeError", "boom"):
        assert leaked not in text


@pytest.mark.parametrize("method, function, phase, params", [
    ("lambda.typecheck", "typecheck", "typecheck", {"source": "1"}),
    ("lambda.interpret", "interpret", "interpret", {"source": "1"}),
    ("lambda.compile", "compile_source", "compile", {"source": "1", "target": "python"}),
])
def test_backend_failure_is_internal_error_and_logged(
    client, monkeypatch, caplog, method, function, phase, params
):
    def boom(*args, **kwargs):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(lambda_service, function, boom)
    with caplog.at_level(logging.ERROR, logger="lambda_rpc"):
        status, body = rpc(client, method, params, id="fail-1")
    assert_clean_internal_error(status, body, "fail-1", phase)
    assert any("boom" in str(r.exc_info[1]) for r in caplog.records if r.exc_info)


def test_timeout_error_code_data_and_id(client, monkeypatch):
    def slow(source):
        raise lambda_service.ExecutionTimeout(5)

    monkeypatch.setattr(lambda_service, "interpret", slow)
    error = err(client, "lambda.interpret", {"source": "1"}, -32012, id="slow")
    assert error["data"] == {"timeoutSeconds": 5}
    assert "5 seconds" in error["message"]
    assert "Traceback" not in json.dumps(error)


def test_real_deadline_terminates_a_long_computation(client, monkeypatch):
    # fib(40) takes far longer than one second in this interpreter.
    monkeypatch.setattr(lambda_service, "INTERPRET_TIMEOUT_SECONDS", 1)
    source = (
        "let fib : sint -> sint = fix fib(n: sint): sint =>"
        " if n <= 1 then n else fib(n - 1) + fib(n - 2) in fib(40) end"
    )
    error = err(client, "lambda.interpret", {"source": source}, -32012, id="fib")
    assert error["data"] == {"timeoutSeconds": 1}
    # The service keeps working afterwards.
    assert ok(client, "lambda.interpret", {"source": "1 + 1"}, id=2)["value"] == "2"


@pytest.mark.parametrize("source", [
    "list_head(list_nil())",  # runtime failure inside LAMBDA3
    "1 / 0",
    "let f : sint -> sint = fix f(n: sint): sint => f(n + 1) in f(0) end",  # recursion
])
def test_evaluation_failures_are_internal_errors_without_details(client, source):
    status, body = rpc(client, "lambda.interpret", {"source": source}, id="rt")
    assert_clean_internal_error(status, body, "rt", "interpret")
    for leaked in ("ZeroDivision", "ValueError", "RecursionError", "list_head"):
        assert leaked not in json.dumps(body)


# --- 9. unbound variable -----------------------------------------------------

@pytest.mark.parametrize("method, extra", [
    ("lambda.typecheck", {}),
    ("lambda.interpret", {}),
    ("lambda.compile", {"target": "python"}),
])
def test_type_checker_rejects_unbound_variable(client, method, extra):
    error = err(client, method, {"source": "x + 1", **extra}, -32011)
    assert error["data"]["detail"] == "unbound variable 'x'"


def test_unbound_variable_is_never_interpreted_or_compiled(client, monkeypatch):
    calls = []
    monkeypatch.setattr(lambda_service, "evaluate", lambda s: calls.append(s))
    monkeypatch.setattr(lambda_service.L, "d0exp_compile", lambda e: calls.append(e))
    err(client, "lambda.interpret", {"source": "x + 1"}, -32011)
    err(client, "lambda.compile", {"source": "x + 1", "target": "python"}, -32011)
    assert calls == []


# --- dispatch boundary (test double) -----------------------------------------

def test_dispatcher_passes_validated_params_to_the_service(client, monkeypatch):
    seen = []
    monkeypatch.setattr(
        lambda_service, "compile_source",
        lambda source, target: seen.append((source, target)) or {"target": target, "code": "X"},
    )
    result = ok(client, "lambda.compile", {"source": " 1 + 2 ", "target": "javascript"})
    assert result == {"target": "javascript", "code": "X"}
    assert seen == [(" 1 + 2 ", "javascript")]


def test_invalid_params_never_reach_the_service(client, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("service must not be called")

    for name in ("typecheck", "interpret", "compile_source"):
        monkeypatch.setattr(lambda_service, name, fail)
    for method, params in [
        ("lambda.typecheck", {}), ("lambda.interpret", {"source": 1}),
        ("lambda.compile", {"source": "1", "target": "ruby"}),
        ("lambda.typecheck", {"source": " "}),
    ]:
        assert rpc(client, method, params)[1]["error"]["code"] == -32602


# --- 10. batches and notifications -------------------------------------------

def call(method, params, id):
    return request(method, params, id)


def notification(method, params):
    return {"jsonrpc": "2.0", "method": method, "params": params}


def test_batch_matches_by_id_and_omits_notifications(client):
    batch = [
        call("lambda.interpret", {"source": "6 * 7"}, "answer"),
        notification("service.health", {}),
        call("lambda.typecheck", {"source": "1 + true"}, "bad"),
        call("service.health", {}, 3),
        call("nope", {}, "unknown"),
    ]
    status, body, _ = post(client, batch)
    assert status == 200 and isinstance(body, list) and len(body) == 4
    by_id = {response["id"]: response for response in body}
    assert set(by_id) == {"answer", "bad", 3, "unknown"}
    assert by_id["answer"]["result"] == {"type": "sint", "value": "42"}
    assert by_id["bad"]["error"]["code"] == -32011
    assert by_id[3]["result"] == HEALTH
    assert by_id["unknown"]["error"]["code"] == -32601
    for response in body:
        assert ("result" in response) != ("error" in response)


def test_batch_responses_can_be_matched_regardless_of_order(client):
    ids = list(range(10))
    batch = [call("lambda.typecheck", {"source": str(i)}, i) for i in ids]
    _, body, _ = post(client, batch)
    assert sorted(r["id"] for r in body) == ids
    assert all(r["result"] == {"type": "sint"} for r in body)


def test_invalid_batch_members_get_null_id_errors(client):
    batch = [
        call("service.health", {}, "ok"),
        "not-a-request-object",
        42,
        {"jsonrpc": "1.0", "method": "service.health", "id": 5},
        {"jsonrpc": "2.0", "method": "service.health", "id": {"bad": 1}},
    ]
    status, body, _ = post(client, batch)
    assert status == 200 and len(body) == 5
    invalid = [r for r in body if r["id"] is None]
    assert len(invalid) == 4
    assert all(r["error"]["code"] == -32600 for r in invalid)
    assert [r for r in body if r["id"] == "ok"][0]["result"] == HEALTH


def test_batch_of_only_invalid_members_is_an_array_of_errors(client):
    status, body, _ = post(client, [1, 2])
    assert status == 200 and len(body) == 2
    assert all(r["id"] is None and r["error"]["code"] == -32600 for r in body)


def test_notification_only_batch_is_204_with_empty_body(client):
    batch = [
        notification("service.health", {}),
        notification("lambda.typecheck", {"source": "1 + 2"}),
    ]
    status, body, response = post(client, batch)
    assert status == 204
    assert response.get_data() == b"" and body is None


def test_batch_notifications_with_errors_still_produce_no_response(client):
    batch = [notification("does.not.exist", {}), notification("lambda.typecheck", {})]
    status, _, response = post(client, batch)
    assert status == 204 and response.get_data() == b""


def test_single_notification_is_204_with_empty_body(client):
    status, body, response = post(client, notification("service.health", {}))
    assert status == 204
    assert response.get_data() == b"" and body is None


def test_single_failing_notification_is_still_204(client):
    status, _, response = post(client, notification("lambda.typecheck", {"source": "if then"}))
    assert status == 204 and response.get_data() == b""


def test_empty_batch_gets_one_invalid_request_object(client):
    status, body, _ = post(client, [])
    assert status == 200
    assert isinstance(body, dict)  # a single object, not an array
    assert body["id"] is None and body["error"]["code"] == -32600


def test_oversized_batch_gets_one_invalid_request_object(client):
    batch = [call("service.health", {}, i) for i in range(jsonrpc.MAX_BATCH_SIZE + 1)]
    status, body, _ = post(client, batch)
    assert status == 200 and isinstance(body, dict)
    assert body["error"]["code"] == -32600
    assert body["error"]["data"]["reason"] == "batch_too_large"


def test_batch_at_size_limit_is_processed(client):
    batch = [call("service.health", {}, i) for i in range(jsonrpc.MAX_BATCH_SIZE)]
    status, body, _ = post(client, batch)
    assert status == 200 and len(body) == jsonrpc.MAX_BATCH_SIZE


def test_a_failing_batch_member_does_not_affect_others(client, monkeypatch):
    def boom(source):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(lambda_service, "typecheck", boom)
    batch = [
        call("lambda.typecheck", {"source": "1"}, "broken"),
        call("service.health", {}, "fine"),
    ]
    _, body, _ = post(client, batch)
    by_id = {r["id"]: r for r in body}
    assert by_id["broken"]["error"]["code"] == -32603
    assert by_id["fine"]["result"] == HEALTH
    assert "Traceback" not in json.dumps(body)


# --- envelope shape ----------------------------------------------------------

def test_responses_have_json_content_type_and_no_extra_members(client):
    response = client.post("/rpc", json=request("service.health", {}, 1))
    assert response.status_code == 200
    assert response.mimetype == "application/json"
    assert set(response.get_json()) == {"jsonrpc", "id", "result"}
    error_response = client.post("/rpc", json=request("nope", {}, 1))
    assert set(error_response.get_json()) == {"jsonrpc", "id", "error"}
