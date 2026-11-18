"""Laziness tests.

Evidence comes from LazyProbe (tests/lazy_probe.py), which counts forced
lazy cells and can raise when a cell beyond a budget is forced. We never look
at a formatted "<lazy>" value.
"""

import inspect
import sys

import pytest

import solver
from lazy_probe import LazyProbe


def test_opening_a_stream_forces_nothing():
    with LazyProbe(budget=0) as probe:  # forcing anything would raise
        stream = solver.open_stream(10)
    assert probe.forced == 0
    assert probe.created >= 1  # a suspended cell was built...
    assert stream.evaluated is False  # ...and is still suspended


@pytest.mark.parametrize("size", [4, 8, 10])
def test_forcing_one_cell_does_not_force_its_tail(size):
    with LazyProbe() as probe:
        stream = solver.open_stream(size)
        event, tail = solver.next_event(stream)
    assert event == {"event": "try", "column": 0, "row": 0, "board": []}
    assert stream.evaluated is True
    assert tail.evaluated is False
    # one cell, and one only: the first event needs no further search
    assert probe.forced == 1


def test_forcing_a_tail_runs_only_the_work_for_the_next_event():
    with LazyProbe() as probe:
        stream = solver.open_stream(10)
        _, tail = solver.next_event(stream)
        before = probe.forced
        event, tail2 = solver.next_event(tail)  # includes one safety check
    assert event["event"] == "place"
    assert probe.forced - before <= 2  # the tail and its inner cell
    assert tail2.evaluated is False


@pytest.mark.parametrize("prefix", [1, 5, 32, 200])
def test_bounded_prefix_leaves_later_work_unforced(prefix):
    # The first event costs one force; every later event costs two (its tail
    # and the cell inside it). So a prefix of k events costs exactly 2k - 1, and
    # a budget of that size proves nothing beyond the prefix was forced.
    with LazyProbe(budget=2 * prefix - 1) as probe:
        stream = solver.open_stream(10)
        events, rest, finished = solver.take_events(stream, prefix)
    assert len(events) == prefix and not finished
    assert rest.evaluated is False
    assert probe.forced == 2 * prefix - 1


def test_work_beyond_the_prefix_would_fail_the_probe():
    # Meta-test: the budget really bites. Asking for one more event than the
    # budget allows raises, so the passing test above is meaningful.
    with LazyProbe(budget=2 * 5 - 2) as probe:  # one force short of 5 events
        with pytest.raises(AssertionError, match="beyond the budget"):
            solver.take_events(solver.open_stream(10), 5)
        assert probe.forced == probe.budget + 1


def test_a_large_board_gives_a_prefix_without_enumerating_the_tree():
    # 10x10 has 724 solutions and an enormous trace; an eager solver could not
    # return in test time. A 500-event prefix forces at most 999 cells.
    with LazyProbe(budget=999):
        events, rest, _ = solver.take_events(solver.open_stream(10), 500)
    assert len(events) == 500
    assert rest.evaluated is False


def test_stream_can_be_abandoned_after_the_first_solution_without_the_rest():
    # Stop at the first solution of 8x8 and check the remaining search was not
    # run: its forced-cell count (3,715 here) is a small fraction of the full search.
    with LazyProbe() as probe:
        stream = solver.open_stream(8)
        found = None
        while found is None:
            events, stream, _ = solver.take_events(stream, 1)
            if events[0]["event"] == "solution":
                found = events[0]["board"]
        first_cost = probe.forced
        assert stream.evaluated is False
    assert found == [0, 4, 7, 5, 2, 6, 1, 3]
    assert first_cost < 5000  # the full 8x8 trace needs ~67,000 forces


def test_forced_cells_are_memoised():
    with LazyProbe() as probe:
        stream = solver.open_stream(6)
        _, tail = solver.next_event(stream)
        first, _ = solver.next_event(tail)
        forced_once = probe.forced
        again, _ = solver.next_event(tail)  # same tail: must not redo the work
    assert again == first
    assert probe.forced == forced_once


def test_stack_depth_is_bounded_independent_of_search_depth():
    # Every continuation hands over through a lazy cell, so the Python stack
    # needed to force one cell does not grow as the search goes deeper. Run a
    # long prefix of the 10x10 search under a recursion limit only ~200 frames
    # above the current depth.
    base = len(inspect.stack(0))
    old = sys.getrecursionlimit()
    sys.setrecursionlimit(base + 200)
    try:
        events, _, _ = solver.take_events(solver.open_stream(10), 32)
        stream = solver.open_stream(10)
        for _ in range(40):
            events, stream, _ = solver.take_events(stream, 32)
    finally:
        sys.setrecursionlimit(old)
    assert events


def test_a_failing_thunk_in_a_custom_continuation_stays_unforced_until_demanded():
    # "Delayed failing computation": the root failure continuation divides by
    # zero. It sits behind the last backtrack, so it must not run while we read
    # events from the front, and it does raise once the stream reaches it.
    stream = solver.stream_from_expression(
        "queens_search(4, solution_cont, lam (u: unit) => lazy_make(lam (v: unit) =>"
        " if 1 / 0 == 0 then stcn_nil() else stcn_nil()))"
    )
    events, stream, finished = solver.take_events(stream, 50)  # safe prefix
    assert len(events) == 50 and not finished
    with pytest.raises(ZeroDivisionError):
        while True:
            events, stream, finished = solver.take_events(stream, 32)
            if finished:
                break
