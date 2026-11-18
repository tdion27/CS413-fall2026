"""HTTP-level tests for the N-Queens JSON-RPC service.

Requests go through Flask's test client to POST /rpc, so both the HTTP transport
(status codes, bodies) and the JSON-RPC envelope are asserted. Searches are the
real LAMBDA3 solver; test doubles are used only for the clock and to inject an
unexpected failure.
"""

import json
import logging
import uuid

import pytest

import jsonrpc
import streams
from app import MAX_BODY_BYTES, create_app
from lazy_probe import LazyProbe
from rpc_helpers import err, ok, post, post_raw, request, rpc
from streams import StreamTable

HEALTH = {"status": "ok", "version": "1.0"}
UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"


class FakeClock:
    def __init__(self):
        self.now = 5000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def table(clock):
    return StreamTable(ttl=60, max_streams=3, clock=clock)


@pytest.fixture
def client(table):
    return create_app(table).test_client()


# ------------------------------------------------------------- service.health

def test_health(client):
    assert ok(client, "service.health", {}) == HEALTH


def test_health_without_params(client):
    assert ok(client, "service.health", ...) == HEALTH


def test_health_rejects_extra_params_and_arrays(client):
    err(client, "service.health", {"x": 1}, -32602)
    err(client, "service.health", [], -32602)


# ---------------------------------------------------------------- queens.open

def test_open_returns_stream_id_and_size(client):
    result = ok(client, "queens.open", {"size": 8})
    assert set(result) == {"stream_id", "size"}
    assert result["size"] == 8
    assert str(uuid.UUID(result["stream_id"])) == result["stream_id"]


@pytest.mark.parametrize("size", [4, 5, 10])
def test_open_accepts_sizes_4_through_10(client, size):
    assert ok(client, "queens.open", {"size": size})["size"] == size


def test_open_does_not_force_the_stream():
    with LazyProbe(budget=0) as probe:
        client = create_app().test_client()
        ok(client, "queens.open", {"size": 10})
    assert probe.forced == 0


@pytest.mark.parametrize("size", [3, 11, 0, -1, 10**9])
def test_open_rejects_out_of_range_sizes(client, table, size):
    error = err(client, "queens.open", {"size": size}, -32602)
    assert error["data"] == {
        "param": "size", "reason": "out_of_range", "min": 4, "max": 10
    }
    assert len(table) == 0  # validated before allocating


@pytest.mark.parametrize("size", ["8", 8.0, 8.5, True, None, [8], {"n": 8}])
def test_open_rejects_non_integer_sizes(client, table, size):
    error = err(client, "queens.open", {"size": size}, -32602)
    assert error["data"]["param"] == "size" and error["data"]["reason"] == "wrong_type"
    assert len(table) == 0


def test_open_requires_size_and_params(client):
    assert err(client, "queens.open", {}, -32602)["data"]["reason"] == "missing"
    assert err(client, "queens.open", ..., -32602)["data"]["reason"] == "missing"
    err(client, "queens.open", [8], -32602)


def test_open_rejects_unknown_parameters_including_source_text(client, table):
    for extra in ({"size": 8, "source": "1 + 1"}, {"size": 8, "function": "x"}):
        err(client, "queens.open", extra, -32602)
    assert len(table) == 0


# ----------------------------------------------------------------- queens.next

def open_stream(client, size=4):
    return ok(client, "queens.open", {"size": size})["stream_id"]


def test_next_returns_events_and_done_false(client):
    stream_id = open_stream(client)
    result = ok(client, "queens.next", {"stream_id": stream_id, "limit": 3})
    assert result["done"] is False
    assert result["events"] == [
        {"event": "try", "column": 0, "row": 0, "board": []},
        {"event": "place", "column": 0, "row": 0, "board": [0]},
        {"event": "try", "column": 0, "row": 1, "board": [0]},
    ]


def test_next_limit_defaults_to_one(client):
    stream_id = open_stream(client)
    assert len(ok(client, "queens.next", {"stream_id": stream_id})["events"]) == 1


@pytest.mark.parametrize("limit", [1, 2, 31, 32])
def test_next_returns_exactly_limit_events_mid_stream(client, limit):
    stream_id = open_stream(client, 8)
    events = ok(client, "queens.next", {"stream_id": stream_id, "limit": limit})["events"]
    assert len(events) == limit


@pytest.mark.parametrize("limit", [0, -1, 33, 100])
def test_next_rejects_out_of_range_limits(client, limit):
    stream_id = open_stream(client)
    error = err(client, "queens.next", {"stream_id": stream_id, "limit": limit}, -32602)
    assert error["data"] == {
        "param": "limit", "reason": "out_of_range", "min": 1, "max": 32
    }


@pytest.mark.parametrize("limit", ["1", 1.0, 2.5, True, None, [1]])
def test_next_rejects_non_integer_limits(client, limit):
    stream_id = open_stream(client)
    error = err(client, "queens.next", {"stream_id": stream_id, "limit": limit}, -32602)
    assert error["data"]["reason"] == "wrong_type"


@pytest.mark.parametrize(
    "stream_id, reason",
    [(5, "wrong_type"), (None, "wrong_type"), ("", "malformed"),
     ("abc", "malformed"), ("ABCDEF00-0000-4000-8000-000000000000", "malformed"),
     ("../../etc/passwd", "malformed")],
)
def test_next_rejects_malformed_stream_ids(client, stream_id, reason):
    error = err(client, "queens.next", {"stream_id": stream_id}, -32602)
    assert error["data"] == {"param": "stream_id", "reason": reason}


def test_next_requires_stream_id_and_rejects_unknown_params(client):
    assert err(client, "queens.next", {}, -32602)["data"]["reason"] == "missing"
    stream_id = open_stream(client)
    err(client, "queens.next", {"stream_id": stream_id, "n": 1}, -32602)


def test_exhaustion_done_flag_and_repeat_next(client):
    stream_id = open_stream(client, 4)
    events, rounds = [], 0
    while True:
        result = ok(client, "queens.next", {"stream_id": stream_id, "limit": 32})
        events.extend(result["events"])
        rounds += 1
        if result["done"]:
            break
        assert len(result["events"]) == 32
    assert events[-1] == {"event": "done"}
    assert result["events"][-1] == {"event": "done"} and len(result["events"]) <= 32
    for _ in range(3):  # repeated next after exhaustion
        assert ok(client, "queens.next", {"stream_id": stream_id, "limit": 32}) == {
            "events": [], "done": True
        }


def test_event_payloads_contain_only_documented_json_fields(client):
    stream_id = open_stream(client, 5)
    seen = set()
    while True:
        result = ok(client, "queens.next", {"stream_id": stream_id, "limit": 32})
        for event in result["events"]:
            seen.add(event["event"])
            expected = {
                "try": {"event", "column", "row", "board"},
                "place": {"event", "column", "row", "board"},
                "reject": {"event", "column", "row", "board"},
                "backtrack": {"event", "column", "row", "board"},
                "solution": {"event", "board"},
                "done": {"event"},
            }[event["event"]]
            assert set(event) == expected
            for key in ("column", "row"):
                assert type(event.get(key, 0)) is int
            assert all(type(c) is int for c in event.get("board", []))
        if result["done"]:
            break
    assert seen == {"try", "place", "reject", "backtrack", "solution", "done"}


# ---------------------------------------------------- queens.close / app errors

def test_close_then_next_is_an_application_error(client):
    stream_id = open_stream(client)
    assert ok(client, "queens.close", {"stream_id": stream_id}) == {"closed": True}
    error = err(client, "queens.next", {"stream_id": stream_id}, -32020)
    assert error["message"] == "Unknown, closed, or expired stream"
    assert error["data"] == {"stream_id": stream_id}
    err(client, "queens.close", {"stream_id": stream_id}, -32020)


def test_unknown_well_formed_id_is_an_application_error(client):
    for method in ("queens.next", "queens.close"):
        error = err(client, method, {"stream_id": UNKNOWN_ID}, -32020)
        assert error["data"] == {"stream_id": UNKNOWN_ID}


def test_close_requires_stream_id(client):
    err(client, "queens.close", {}, -32602)
    err(client, "queens.close", {"stream_id": UNKNOWN_ID, "x": 1}, -32602)


def test_expired_stream_is_an_application_error(client, clock):
    stream_id = open_stream(client)
    clock.now += 61
    err(client, "queens.next", {"stream_id": stream_id}, -32020)


def test_activity_keeps_a_stream_alive(client, clock):
    stream_id = open_stream(client)
    for _ in range(4):
        clock.now += 50
        ok(client, "queens.next", {"stream_id": stream_id})


def test_exhausted_streams_are_cleaned_up_by_close_or_expiry(client, table, clock):
    stream_id = open_stream(client, 4)
    while not ok(client, "queens.next", {"stream_id": stream_id, "limit": 32})["done"]:
        pass
    assert stream_id in table
    ok(client, "queens.close", {"stream_id": stream_id})
    assert len(table) == 0
    other = open_stream(client, 4)
    clock.now += 61
    assert other not in table


def test_stream_cap_is_a_documented_error(client):
    ids = [open_stream(client) for _ in range(3)]
    error = err(client, "queens.open", {"size": 4}, -32021)
    assert error["data"] == {"max_streams": 3}
    ok(client, "queens.close", {"stream_id": ids[0]})
    open_stream(client)


# ------------------------------------------------------- envelope and errors

@pytest.mark.parametrize("request_id", [1, 0, -7, "abc", "", 1.5, None])
def test_ids_are_preserved(client, request_id):
    status, body = rpc(client, "service.health", {}, request_id)
    assert status == 200 and body["id"] == request_id and body["result"] == HEALTH
    assert list(body) == ["jsonrpc", "id", "result"]


def test_error_responses_preserve_the_id(client):
    for request_id in (41, "x-9", None):
        status, body = rpc(client, "queens.nope", {}, request_id)
        assert body["id"] == request_id and body["error"]["code"] == -32601
        err(client, "queens.next", {"stream_id": UNKNOWN_ID}, -32020, id=request_id)


def test_notification_gets_204_and_no_body(client):
    payload = {"jsonrpc": "2.0", "method": "service.health", "params": {}}
    status, body, response = post(client, payload)
    assert status == 204 and body is None and response.get_data() == b""


def test_notification_still_performs_its_side_effect(client, table):
    stream_id = open_stream(client)
    payload = {"jsonrpc": "2.0", "method": "queens.close",
               "params": {"stream_id": stream_id}}
    assert post(client, payload)[0] == 204
    assert stream_id not in table


def test_notification_errors_are_not_reported(client):
    for payload in (
        {"jsonrpc": "2.0", "method": "queens.nope"},
        {"jsonrpc": "2.0", "method": "queens.open", "params": {"size": 99}},
        {"jsonrpc": "2.0", "method": "queens.next", "params": {"stream_id": UNKNOWN_ID}},
    ):
        status, body, _ = post(client, payload)
        assert status == 204 and body is None


def test_a_null_id_is_a_call_not_a_notification(client):
    status, body, _ = post(client, request("service.health", {}, None))
    assert status == 200 and body["id"] is None


def test_parse_error(client):
    for raw in (b"{", b"", b"not json", b'{"jsonrpc": "2.0",}', b"[1, 2",
                b'{"id": NaN}'):
        status, body, _ = post_raw(client, raw)
        assert status == 200
        assert body["error"]["code"] == -32700 and body["id"] is None


@pytest.mark.parametrize(
    "payload",
    [
        [],
        1,
        "x",
        None,
        {"method": "service.health", "id": 1},
        {"jsonrpc": "1.0", "method": "service.health", "id": 1},
        {"jsonrpc": 2.0, "method": "service.health", "id": 1},
        {"jsonrpc": "2.0", "id": 1},
        {"jsonrpc": "2.0", "method": 5, "id": 1},
        {"jsonrpc": "2.0", "method": None, "id": 1},
        {"jsonrpc": "2.0", "method": "service.health", "params": 5, "id": 1},
        {"jsonrpc": "2.0", "method": "service.health", "params": "x", "id": 1},
        {"jsonrpc": "2.0", "method": "service.health", "id": True},
        {"jsonrpc": "2.0", "method": "service.health", "id": {"a": 1}},
        {"jsonrpc": "2.0", "method": "service.health", "id": [1]},
    ],
)
def test_invalid_requests(client, payload):
    status, body, _ = post(client, payload)
    assert status == 200
    assert body["error"]["code"] == -32600 and body["id"] is None
    assert "reason" in body["error"]["data"]


@pytest.mark.parametrize(
    "method",
    ["queens.nope", "Queens.Open", "queens.OPEN", "queens", "", "queens.open ",
     "lambda.interpret", "lambda.typecheck", "rpc.discover", "__import__",
     "eval", "queens.evaluate", "stream.next"],
)
def test_unknown_methods(client, method):
    error = err(client, method, {"source": "1+1"}, -32601)
    assert error["data"] == {"method": method}


def test_array_params_are_rejected_for_every_method(client):
    for method in ("queens.open", "queens.next", "queens.close"):
        err(client, method, [], -32602)


def test_unexpected_failure_is_a_generic_internal_error(client, table, caplog):
    def explode(stream_id, limit=1):
        raise RuntimeError("secret detail at /Users/someone/private.py")

    stream_id = open_stream(client)
    table.next = explode
    with caplog.at_level(logging.ERROR, logger="queens_rpc"):
        status, raw = None, None
        response = client.post(
            "/rpc",
            data=json.dumps(request("queens.next", {"stream_id": stream_id})),
            content_type="application/json",
        )
    text = response.get_data(as_text=True)
    body = json.loads(text)
    assert response.status_code == 200
    assert body["error"] == {
        "code": -32603, "message": "Internal error", "data": {"phase": "next"}
    }
    for leak in ("secret", "/Users", "private.py", "Traceback", "RuntimeError"):
        assert leak not in text
    assert "secret detail" in caplog.text  # logged for the operator only


def test_responses_never_contain_tracebacks_paths_or_closures(client):
    stream_id = open_stream(client)
    texts = [
        client.post("/rpc", data=json.dumps(p), content_type="application/json")
        .get_data(as_text=True)
        for p in (
            request("queens.next", {"stream_id": stream_id, "limit": 32}),
            request("queens.open", {"size": "x"}),
            request("queens.zzz", {}),
            request("queens.next", {"stream_id": UNKNOWN_ID}),
        )
    ]
    for text in texts:
        for leak in ("Traceback", "/Users", ".py", "<lam", "<fix", "<lazy", "D0V"):
            assert leak not in text


# ----------------------------------------------------------------- batches

def test_batch_members_run_in_order_and_stream_state_advances(client):
    stream_id = open_stream(client, 5)
    batch = [
        request("queens.next", {"stream_id": stream_id, "limit": 2}, id=1),
        request("queens.next", {"stream_id": stream_id, "limit": 2}, id=2),
        request("queens.next", {"stream_id": stream_id, "limit": 2}, id=3),
    ]
    status, body, _ = post(client, batch)
    assert status == 200 and [r["id"] for r in body] == [1, 2, 3]
    batched = [e for r in body for e in r["result"]["events"]]
    reference_id = open_stream(client, 5)
    single = ok(client, "queens.next", {"stream_id": reference_id, "limit": 6})["events"]
    assert batched == single  # no skipped or repeated events


def test_batch_members_succeed_or_fail_independently(client):
    stream_id = open_stream(client)
    batch = [
        request("service.health", {}, id="a"),
        request("queens.close", {"stream_id": stream_id}, id="b"),
        request("queens.next", {"stream_id": stream_id}, id="c"),   # now unknown
        request("queens.open", {"size": 2}, id="d"),                # invalid
        {"jsonrpc": "2.0", "method": "service.health"},             # notification
        7,                                                          # not an object
    ]
    status, body, _ = post(client, batch)
    assert status == 200
    by_id = {r["id"]: r for r in body}
    assert by_id["a"]["result"] == HEALTH
    assert by_id["b"]["result"] == {"closed": True}
    assert by_id["c"]["error"]["code"] == -32020
    assert by_id["d"]["error"]["code"] == -32602
    assert by_id[None]["error"]["code"] == -32600
    assert len(body) == 5  # the notification produced no response


def test_batch_spanning_two_streams(client):
    a, b = open_stream(client, 5), open_stream(client, 6)
    status, body, _ = post(client, [
        request("queens.next", {"stream_id": a, "limit": 4}, id=1),
        request("queens.next", {"stream_id": b, "limit": 4}, id=2),
    ])
    assert len(body[0]["result"]["events"]) == len(body[1]["result"]["events"]) == 4


def test_batch_of_only_notifications_is_204(client):
    note = {"jsonrpc": "2.0", "method": "service.health"}
    assert post(client, [note, note])[0] == 204


def test_empty_batch_and_oversized_batch_are_invalid_requests(client):
    status, body, _ = post(client, [])
    assert body["error"]["code"] == -32600
    status, body, _ = post(client, [request("service.health", {}, i)
                                    for i in range(jsonrpc.MAX_BATCH_SIZE + 1)])
    assert body["error"]["code"] == -32600
    assert body["error"]["data"] == {"reason": "batch_too_large"}


# ---------------------------------------------------------------- transport

def test_media_type_must_be_json(client):
    for content_type in ("text/plain", "application/x-www-form-urlencoded",
                         "application/jsonp"):
        status, _, _ = post_raw(client, b"{}", content_type)
        assert status == 415


def test_json_media_type_with_charset_is_accepted(client):
    payload = json.dumps(request("service.health", {})).encode()
    status, body, _ = post_raw(client, payload, "application/json; charset=utf-8")
    assert status == 200 and body["result"] == HEALTH


def test_non_post_methods_get_405(client):
    for method in ("get", "put", "delete", "patch"):
        response = getattr(client, method)("/rpc")
        assert response.status_code == 405
        assert response.headers["Allow"] == "POST"


def test_unknown_paths_get_404(client):
    for path in ("/rpc/", "/api", "/queens", "/static/../app.py", "/app.py",
                 "/static/missing.js"):
        assert client.get(path).status_code == 404


def test_oversized_body_gets_413(client):
    status, _, _ = post_raw(client, b" " * (MAX_BODY_BYTES + 1))
    assert status == 413


def test_http_error_bodies_are_not_json_rpc(client):
    body = client.get("/rpc").get_json()
    assert "jsonrpc" not in body and "httpError" in body
