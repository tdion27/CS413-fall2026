"""End-to-end runs of the whole stack: HTTP -> RPC -> stream table -> LAMBDA3."""

import json
import threading
import urllib.request

import pytest
from werkzeug.serving import make_server

from app import create_app
from queens_reference import KNOWN_COUNTS, replay_trace, solutions
from rpc_helpers import err, ok, post, request


def run_to_completion(client, size, limit=32):
    """Open a stream and read it to the end through POST /rpc."""
    opened = ok(client, "queens.open", {"size": size})
    stream_id = opened["stream_id"]
    events, calls, max_batch = [], 0, 0
    while True:
        result = ok(client, "queens.next", {"stream_id": stream_id, "limit": limit})
        calls += 1
        max_batch = max(max_batch, len(result["events"]))
        events.extend(result["events"])
        if result["done"]:
            return stream_id, events, calls, max_batch
        assert result["events"], "a stream that is not done must make progress"


@pytest.fixture(scope="module")
def eight_queens_run():
    client = create_app().test_client()
    stream_id, events, calls, max_batch = run_to_completion(client, 8)
    return client, stream_id, events, calls, max_batch


def test_8x8_flow_open_to_92_solutions_and_done(eight_queens_run):
    _, _, events, calls, max_batch = eight_queens_run
    boards = [tuple(e["board"]) for e in events if e["event"] == "solution"]
    assert len(boards) == 92 and len(set(boards)) == 92
    assert all(len(board) == 8 for board in boards)
    assert boards == list(solutions(8))  # deterministic depth-first order
    assert events[-1] == {"event": "done"}
    assert sum(e["event"] == "done" for e in events) == 1
    assert max_batch <= 32 and calls > 1000  # delivered incrementally
    assert replay_trace(8, events) == boards  # every event is a legal step


def test_8x8_after_completion_next_is_empty_and_done_then_close(eight_queens_run):
    client, stream_id, _, _, _ = eight_queens_run
    assert ok(client, "queens.next", {"stream_id": stream_id, "limit": 32}) == {
        "events": [], "done": True
    }
    assert ok(client, "queens.close", {"stream_id": stream_id}) == {"closed": True}
    err(client, "queens.next", {"stream_id": stream_id}, -32020)


@pytest.mark.parametrize("size", [4, 5, 6, 7])
def test_every_small_size_end_to_end(size):
    client = create_app().test_client()
    _, events, _, _ = run_to_completion(client, size, limit=32)
    boards = [tuple(e["board"]) for e in events if e["event"] == "solution"]
    assert len(boards) == KNOWN_COUNTS[size]
    assert replay_trace(size, events) == boards


def test_a_9x9_and_10x10_prefix_is_served_without_finishing_the_search():
    client = create_app().test_client()
    for size in (9, 10):
        stream_id = ok(client, "queens.open", {"size": size})["stream_id"]
        for _ in range(5):
            result = ok(client, "queens.next", {"stream_id": stream_id, "limit": 32})
            assert len(result["events"]) == 32 and result["done"] is False
        ok(client, "queens.close", {"stream_id": stream_id})


# ----------------------------------------------------------- real HTTP socket

@pytest.fixture
def live_server():
    app = create_app()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    thread.join()


def call(base, method, params=..., id=1, raw=None):
    data = raw if raw is not None else json.dumps(request(method, params, id)).encode()
    req = urllib.request.Request(
        base + "/rpc", data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        body = response.read()
        return response.status, (json.loads(body) if body else None)


def test_real_socket_full_6x6_flow(live_server):
    status, body = call(live_server, "service.health", {})
    assert status == 200 and body["result"]["status"] == "ok"
    stream_id = call(live_server, "queens.open", {"size": 6})[1]["result"]["stream_id"]
    events = []
    while True:
        _, body = call(live_server, "queens.next", {"stream_id": stream_id, "limit": 32})
        events.extend(body["result"]["events"])
        if body["result"]["done"]:
            break
    assert sum(e["event"] == "solution" for e in events) == 4
    assert replay_trace(6, events) == list(solutions(6))
    status, _ = call(live_server, "queens.close", {"stream_id": stream_id})
    assert status == 200
    notification = json.dumps({"jsonrpc": "2.0", "method": "service.health"}).encode()
    assert call(live_server, None, raw=notification) == (204, None)


def test_real_socket_concurrent_clients_get_independent_complete_streams(live_server):
    results, errors = {}, []

    def client_thread(name, size):
        try:
            stream_id = call(live_server, "queens.open", {"size": size})[1]["result"]["stream_id"]
            events = []
            while True:
                _, body = call(live_server, "queens.next",
                               {"stream_id": stream_id, "limit": 32})
                events.extend(body["result"]["events"])
                if body["result"]["done"]:
                    break
            results[name] = events
        except Exception as error:  # pragma: no cover
            errors.append(error)

    threads = [threading.Thread(target=client_thread, args=(f"t{i}", 5 + i % 2))
               for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and len(results) == 6
    for name, events in results.items():
        size = 5 + int(name[1:]) % 2
        assert replay_trace(size, events) == list(solutions(size))
