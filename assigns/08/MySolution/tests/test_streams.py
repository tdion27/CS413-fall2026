"""Stream table tests: lifecycle, limits, expiry, cleanup, concurrency.

The solver is the real LAMBDA3 implementation. Only the clock (and, for the
failure test, one injected taker) is a test double.
"""

import json
import threading
import uuid

import pytest

import solver
import streams
from lazy_probe import LazyProbe
from queens_reference import KNOWN_COUNTS
from streams import StreamTable, TooManyStreams, UnknownStream


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def table(clock):
    return StreamTable(ttl=60, max_streams=3, clock=clock)


def drain(table, stream_id, limit=32):
    events = []
    while True:
        batch, done = table.next(stream_id, limit)
        events.extend(batch)
        if done:
            return events


# ------------------------------------------------------------------ open

def test_open_returns_a_uuid_and_the_size(table):
    stream_id, size = table.open(6)
    assert size == 6
    assert str(uuid.UUID(stream_id, version=4)) == stream_id


def test_ids_are_distinct_and_streams_independent(table):
    a, _ = table.open(5)
    b, _ = table.open(5)
    assert a != b
    first_a, _ = table.next(a, 3)
    first_b, _ = table.next(b, 3)
    assert first_a == first_b  # same search, separate positions
    more_a, _ = table.next(a, 3)
    assert more_a != first_a  # a advanced; b did not


def test_open_does_not_force_the_stream():
    with LazyProbe(budget=0) as probe:  # forcing anything would raise
        table = StreamTable()
        stream_id, _ = table.open(10)
    assert probe.forced == 0
    assert stream_id in table


@pytest.mark.parametrize("bad", [3, 11, 0, -4, True, 8.0, "8", None])
def test_open_validates_size_before_allocating(bad):
    calls = []
    table = StreamTable(open_stream=lambda size: calls.append(size))
    with pytest.raises(ValueError):
        table.open(bad)
    assert calls == [] and len(table) == 0


@pytest.mark.parametrize("size", [4, 10])
def test_open_accepts_the_size_limits(size):
    table = StreamTable()
    stream_id, returned = table.open(size)
    assert returned == size and stream_id in table


# ------------------------------------------------------------------ next

def test_next_respects_limits_1_and_32(table):
    stream_id, _ = table.open(8)
    events, done = table.next(stream_id, 1)
    assert len(events) == 1 and not done
    events, done = table.next(stream_id, 32)
    assert len(events) == 32 and not done
    events, done = table.next(stream_id)  # default limit is 1
    assert len(events) == 1


@pytest.mark.parametrize("bad", [0, -1, 33, 1000, True, 1.0, "1", None])
def test_next_validates_limit(table, bad):
    stream_id, _ = table.open(4)
    with pytest.raises(ValueError):
        table.next(stream_id, bad)


def test_next_returns_events_in_order_without_gaps(table):
    stream_id, _ = table.open(5)
    pieces = []
    for limit in (1, 7, 32, 2, 32):
        pieces.extend(table.next(stream_id, limit)[0])
    reference = solver.take_events(solver.open_stream(5), len(pieces))[0]
    assert pieces == reference


def test_next_never_forces_beyond_the_requested_events(table):
    with LazyProbe() as probe:
        stream_id, _ = table.open(10)
        table.next(stream_id, 5)
    assert probe.forced == 2 * 5 - 1


# ------------------------------------------------------------ exhaustion

def test_exhaustion_sets_done_with_the_final_event_and_returns_fewer(table):
    stream_id, _ = table.open(4)
    events, done = [], False
    sizes = []
    while not done:
        batch, done = table.next(stream_id, 32)
        sizes.append(len(batch))
        events.extend(batch)
    assert events[-1] == {"event": "done"}
    assert sum(e["event"] == "done" for e in events) == 1
    assert sizes[-1] <= 32 and all(n == 32 for n in sizes[:-1])
    assert sum(e["event"] == "solution" for e in events) == KNOWN_COUNTS[4]


def test_done_is_true_only_in_the_response_that_contains_done(table):
    stream_id, _ = table.open(4)
    while True:
        events, done = table.next(stream_id, 5)
        has_done_event = any(e["event"] == "done" for e in events)
        assert done == has_done_event
        if done:
            break


def test_repeated_next_after_exhaustion_is_empty_and_done(table):
    stream_id, _ = table.open(4)
    drain(table, stream_id)
    for _ in range(3):
        assert table.next(stream_id, 32) == ([], True)
    assert table.next(stream_id, 1) == ([], True)


def test_exhaustion_releases_the_lazy_stream_but_keeps_the_id(table):
    stream_id, _ = table.open(4)
    assert table._entries[stream_id].stream is not None
    drain(table, stream_id)
    assert table._entries[stream_id].stream is None  # continuations released
    assert stream_id in table  # marker remains until closed or expired


def test_exhausted_stream_can_be_closed_and_then_is_unknown(table):
    stream_id, _ = table.open(4)
    drain(table, stream_id)
    table.close(stream_id)
    assert stream_id not in table
    with pytest.raises(UnknownStream):
        table.next(stream_id)


# ------------------------------------------------------------ close/unknown

def test_close_removes_the_stream(table):
    stream_id, _ = table.open(6)
    table.next(stream_id, 3)
    assert table.close(stream_id) is None
    assert len(table) == 0
    with pytest.raises(UnknownStream):
        table.next(stream_id)


def test_close_twice_is_an_error(table):
    stream_id, _ = table.open(6)
    table.close(stream_id)
    with pytest.raises(UnknownStream):
        table.close(stream_id)


@pytest.mark.parametrize(
    "bad", ["", "nope", str(uuid.uuid4()), "../../etc/passwd", 7, None, ["x"]]
)
def test_unknown_ids_are_rejected(table, bad):
    with pytest.raises(UnknownStream):
        table.next(bad)
    with pytest.raises(UnknownStream):
        table.close(bad)


def test_closing_one_stream_leaves_others_alone(table):
    a, _ = table.open(5)
    b, _ = table.open(5)
    table.close(a)
    assert b in table and a not in table
    assert table.next(b, 2)[0]


# ----------------------------------------------------------------- expiry

def test_stream_expires_after_the_inactivity_lifetime(table, clock):
    stream_id, _ = table.open(5)
    clock.advance(60)  # exactly the lifetime: still alive
    assert stream_id in table
    clock.advance(0.01)
    assert stream_id not in table
    with pytest.raises(UnknownStream):
        table.next(stream_id)
    with pytest.raises(UnknownStream):
        table.close(stream_id)


def test_activity_extends_the_lifetime(table, clock):
    stream_id, _ = table.open(5)
    for _ in range(5):
        clock.advance(50)
        table.next(stream_id)  # each call resets the inactivity timer
    assert stream_id in table
    clock.advance(61)
    assert stream_id not in table


def test_expiry_is_swept_whenever_the_table_is_touched(table, clock):
    a, _ = table.open(5)
    b, _ = table.open(5)
    clock.advance(30)
    table.next(b)  # b is active, a is idle
    clock.advance(40)  # a idle 70 s (expired), b idle 40 s
    c, _ = table.open(5)  # opening sweeps a
    assert a not in table
    assert b in table and c in table and len(table) == 2


def test_expired_exhausted_marker_is_cleaned_up_too(table, clock):
    stream_id, _ = table.open(4)
    drain(table, stream_id)
    clock.advance(61)
    assert table.sweep() == 1
    assert len(table) == 0


def test_expired_id_looks_like_an_unknown_id(table, clock):
    stream_id, _ = table.open(5)
    clock.advance(1000)
    with pytest.raises(UnknownStream) as expired:
        table.next(stream_id)
    with pytest.raises(UnknownStream) as unknown:
        table.next(str(uuid.uuid4()))
    assert type(expired.value) is type(unknown.value)


# -------------------------------------------------------------------- cap

def test_open_stream_cap(table):
    ids = [table.open(5)[0] for _ in range(3)]
    with pytest.raises(TooManyStreams):
        table.open(5)
    table.close(ids[0])  # closing frees a slot
    table.open(5)
    assert len(table) == 3


def test_expiry_frees_slots(table, clock):
    for _ in range(3):
        table.open(5)
    clock.advance(61)
    table.open(5)  # the sweep happens before the cap check
    assert len(table) == 1


def test_exhausted_markers_count_towards_the_cap_until_closed(table):
    ids = [table.open(4)[0] for _ in range(3)]
    drain(table, ids[0])
    with pytest.raises(TooManyStreams):
        table.open(4)
    table.close(ids[0])
    table.open(4)


def test_failed_open_leaves_no_state():
    def boom(size):
        raise RuntimeError("no")

    table = StreamTable(open_stream=boom)
    with pytest.raises(RuntimeError):
        table.open(5)
    assert len(table) == 0


# ---------------------------------------------------------------- failure

def test_a_failure_while_forcing_removes_the_stream():
    def failing_take(stream, limit):
        raise RuntimeError("interpreter exploded")

    table = StreamTable(take_events=failing_take)
    stream_id, _ = table.open(5)
    with pytest.raises(RuntimeError):
        table.next(stream_id)
    assert stream_id not in table  # never reused half-advanced
    with pytest.raises(UnknownStream):
        table.next(stream_id)


# ------------------------------------------------------------ concurrency

def test_concurrent_next_calls_on_one_stream_neither_skip_nor_repeat():
    table = StreamTable(max_streams=2)
    stream_id, _ = table.open(6)
    collected, errors = [], []
    guard = threading.Lock()

    def worker():
        try:
            for _ in range(10):
                events, _ = table.next(stream_id, 3)
                with guard:
                    collected.extend(events)
        except Exception as error:  # pragma: no cover - reported below
            errors.append(error)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert len(collected) == 8 * 10 * 3
    # Events of one search are pairwise distinct, so the union of everything
    # returned must be exactly the first 240 events, each once.
    reference = solver.take_events(solver.open_stream(6), len(collected))[0]
    key = lambda event: json.dumps(event, sort_keys=True)
    assert sorted(map(key, collected)) == sorted(map(key, reference))


def test_close_racing_with_next_is_safe():
    table = StreamTable()
    stream_id, _ = table.open(6)
    outcomes = []

    def reader():
        try:
            for _ in range(50):
                table.next(stream_id, 2)
            outcomes.append("ok")
        except UnknownStream:
            outcomes.append("closed")

    threads = [threading.Thread(target=reader) for _ in range(4)]
    for thread in threads:
        thread.start()
    table.close(stream_id)
    for thread in threads:
        thread.join()
    assert set(outcomes) <= {"ok", "closed"} and len(outcomes) == 4
    assert stream_id not in table
