"""Solver tests: every test here runs the real LAMBDA3 implementation."""

import pytest

import solver
from queens_reference import KNOWN_COUNTS, replay_trace, solutions

E = "(sint, sint, sint, List[sint])"
STREAM_E = f"Strm[{E}]"


def full_trace(size: int) -> list[dict]:
    """Drain the stream for `size`, in batches like the service does."""
    stream = solver.open_stream(size)
    events: list[dict] = []
    while True:
        batch, stream, finished = solver.take_events(stream, 32)
        events.extend(batch)
        if finished:
            return events


def solution_boards(events: list[dict]) -> list[tuple[int, ...]]:
    return [tuple(e["board"]) for e in events if e["event"] == "solution"]


@pytest.fixture(scope="module")
def trace8() -> list[dict]:
    """The complete 8x8 trace (about 13 s), computed once for this module."""
    return full_trace(8)


# --------------------------------------------- 1. pure helpers / safety checks

def safe(column: int, board_newest_first: list[int]) -> bool:
    """Run the LAMBDA3 CPS check_safe with R = sint: on_safe -> 1, on_conflict -> 0."""
    board = "list_nil()"
    for queen in reversed(board_newest_first):
        board = f"list_cons({queen}, {board})"
    result = solver.evaluate_expression(
        f"check_safe({column}, 1, {board}, lam (u: unit) => 1, lam (u: unit) => 0)"
    )
    return result == "1"


def test_empty_board_is_safe():
    assert safe(3, [])


def test_same_column_conflicts():
    # a queen directly above in the same column (distance 1) and further up
    assert not safe(2, [2])
    assert not safe(2, [0, 2])  # distance 2 shares the column


@pytest.mark.parametrize(
    "column, board, why",
    [
        (2, [1], "up-left diagonal, distance 1"),
        (2, [3], "up-right diagonal, distance 1"),
        (2, [5, 0], "up-left diagonal, distance 2"),
        (2, [5, 4], "up-right diagonal, distance 2"),
        (0, [7, 7, 3], "up-right diagonal, distance 3"),
        (6, [0, 0, 3], "up-left diagonal, distance 3"),
    ],
)
def test_diagonal_conflicts(column, board, why):
    assert not safe(column, board), why


@pytest.mark.parametrize(
    "column, board",
    [(2, [0]), (0, [2]), (3, [1, 3 + 5]), (4, [6, 0, 2]), (0, [2, 4, 1, 3])],
)
def test_safe_placements(column, board):
    assert safe(column, board)


def test_check_safe_stops_at_first_conflict():
    # The nearest queen conflicts; a failing computation sits later in the
    # board. Because the checker is CPS and short-circuits, on_conflict runs
    # without ever looking at it. (list_head of an empty list would raise.)
    result = solver.evaluate_expression(
        "check_safe(2, 1, list_cons(1, list_nil()),"
        " lam (u: unit) => 1, lam (u: unit) => 0)"
    )
    assert result == "0"


def test_check_safe_agrees_with_reference_everywhere():
    from queens_reference import attacks

    for column in range(6):
        for board in ([], [0], [1], [3, 0], [4, 2], [1, 3, 5], [0, 2, 4, 1]):
            row_order = list(reversed(board))
            assert safe(column, board) == (
                not attacks(column, len(board), row_order)
            ), (column, board)


def test_extend_and_event_constructors():
    assert solver.evaluate_expression("extend(2, list_cons(0, list_nil()))") == "[2, 0]"
    assert solver.evaluate_expression("ev_try(1, 2, list_nil())") == "(0, 1, 2, [])"
    assert solver.evaluate_expression("ev_place(1, 2, list_nil())") == "(1, 1, 2, [])"
    assert solver.evaluate_expression("ev_reject(1, 2, list_nil())") == "(2, 1, 2, [])"
    assert solver.evaluate_expression("ev_backtrack(1, 2, list_nil())") == "(3, 1, 2, [])"
    assert solver.evaluate_expression("ev_done()") == "(5, -1, -1, [])"


# ------------------------------------------ 2. CPS success and failure paths

def test_success_continuation_receives_board_and_resume():
    # A success continuation that DROPS `resume` ends the search at the first
    # solution: the stream is try/place/.../solution and nothing else (no
    # backtrack, no further solutions, no done). This only works if the search
    # hands control to on_solution instead of returning a result to a caller.
    stream = solver.stream_from_expression(
        "queens_search(4,"
        f" lam (p: (List[sint], unit -> {STREAM_E})) =>"
        "   emit_lazy(ev_solution(p.0), empty_events),"
        " root_exhausted)"
    )
    events = []
    while stream is not None:
        batch, stream, finished = solver.take_events(stream, 32)
        events.extend(batch)
        if finished:
            break
    assert events[-1] == {"event": "solution", "board": [1, 3, 0, 2]}
    assert all(e["event"] != "done" for e in events)
    assert solution_boards(events) == [(1, 3, 0, 2)]


def test_success_continuation_resume_continues_the_search():
    # Pass `resume` through and the very next event is the backtrack that
    # undoes the last queen, followed by the search for solution two.
    events = full_trace(4)
    index = next(i for i, e in enumerate(events) if e["event"] == "solution")
    assert events[index + 1] == {
        "event": "backtrack", "column": 2, "row": 3, "board": [1, 3, 0]
    }
    assert solution_boards(events) == [(1, 3, 0, 2), (2, 0, 3, 1)]


def test_failure_continuation_at_root_decides_how_the_stream_ends():
    # Replace the root failure continuation: instead of emitting `done` it ends
    # the stream silently. Both solutions are still found.
    stream = solver.stream_from_expression(
        "queens_search(4, solution_cont, empty_events)"
    )
    events = []
    while stream is not None:
        batch, stream, finished = solver.take_events(stream, 32)
        events.extend(batch)
        if finished:
            break
    assert solution_boards(events) == [(1, 3, 0, 2), (2, 0, 3, 1)]
    assert all(e["event"] != "done" for e in events)


def test_conflict_path_resumes_at_next_candidate():
    events = full_trace(6)
    for i, event in enumerate(events):
        if event["event"] == "reject":
            following = events[i + 1]
            # resumes at column + 1 of the same row, or the row is full
            if event["column"] + 1 < 6:
                assert following["event"] == "try"
                assert (following["column"], following["row"]) == (
                    event["column"] + 1, event["row"],
                )
            else:
                assert following["event"] == "backtrack"


def test_failure_path_backtracks_then_tries_next_column():
    events = full_trace(6)
    for i, event in enumerate(events):
        if event["event"] == "backtrack":
            following = events[i + 1]
            if event["column"] + 1 < 6:
                assert following["event"] == "try"
                assert (following["column"], following["row"]) == (
                    event["column"] + 1, event["row"],
                )
            else:
                assert following["event"] in ("backtrack", "done")


# ---------------------------------------- 3. solutions, order, no duplicates

def test_8x8_has_exactly_92_distinct_boards_in_deterministic_order(trace8):
    boards = solution_boards(trace8)
    assert len(boards) == 92
    assert len(set(boards)) == 92
    assert all(len(board) == 8 for board in boards)
    # Depth first, rows top to bottom, columns left to right => lexicographic.
    assert boards == sorted(boards)
    assert boards == list(solutions(8))
    assert boards[0] == (0, 4, 7, 5, 2, 6, 1, 3)
    assert boards[-1] == (7, 3, 0, 2, 5, 1, 6, 4)


def test_8x8_trace_is_deterministic():
    first = solver.take_events(solver.open_stream(8), 300)[0]
    second = solver.take_events(solver.open_stream(8), 300)[0]
    assert first == second


@pytest.mark.parametrize("size", [1, 2, 3, 4, 5, 6, 7])
def test_solution_counts_for_small_sizes(size):
    boards = solution_boards(full_trace(size))
    assert len(boards) == KNOWN_COUNTS[size]
    assert boards == list(solutions(size))


# ------------------------------------------------------------- 4. events

def test_first_events_for_4x4_have_exact_snapshots_and_coordinates():
    events, _, finished = solver.take_events(solver.open_stream(4), 14)
    assert not finished
    assert events == [
        {"event": "try", "column": 0, "row": 0, "board": []},
        {"event": "place", "column": 0, "row": 0, "board": [0]},
        {"event": "try", "column": 0, "row": 1, "board": [0]},
        {"event": "reject", "column": 0, "row": 1, "board": [0]},
        {"event": "try", "column": 1, "row": 1, "board": [0]},
        {"event": "reject", "column": 1, "row": 1, "board": [0]},
        {"event": "try", "column": 2, "row": 1, "board": [0]},
        {"event": "place", "column": 2, "row": 1, "board": [0, 2]},
        {"event": "try", "column": 0, "row": 2, "board": [0, 2]},
        {"event": "reject", "column": 0, "row": 2, "board": [0, 2]},
        {"event": "try", "column": 1, "row": 2, "board": [0, 2]},
        {"event": "reject", "column": 1, "row": 2, "board": [0, 2]},
        {"event": "try", "column": 2, "row": 2, "board": [0, 2]},
        {"event": "reject", "column": 2, "row": 2, "board": [0, 2]},
    ]


def test_every_event_kind_appears_with_required_fields():
    events = full_trace(5)
    kinds = {e["event"] for e in events}
    assert kinds == {"try", "place", "reject", "backtrack", "solution", "done"}
    for event in events:
        kind = event["event"]
        if kind in ("try", "place", "reject", "backtrack"):
            assert set(event) == {"event", "column", "row", "board"}
            assert 0 <= event["column"] < 5 and 0 <= event["row"] < 5
        elif kind == "solution":
            assert set(event) == {"event", "board"}
            assert len(event["board"]) == 5
        else:
            assert event == {"event": "done"}


def test_place_snapshot_includes_the_queen_and_try_snapshot_excludes_it():
    events = full_trace(5)
    for event in events:
        if event["event"] == "place":
            assert event["board"][event["row"]] == event["column"]
            assert len(event["board"]) == event["row"] + 1
        if event["event"] in ("try", "reject"):
            assert len(event["board"]) == event["row"]


def test_done_is_emitted_exactly_once_and_last(trace8):
    assert trace8[-1] == {"event": "done"}
    assert sum(e["event"] == "done" for e in trace8) == 1


@pytest.mark.parametrize("size", [1, 2, 3, 4, 5, 6])
def test_whole_trace_matches_an_independent_model_of_the_search(size):
    events = full_trace(size)
    assert replay_trace(size, events) == list(solutions(size))


def test_whole_8x8_trace_matches_the_model(trace8):
    assert replay_trace(8, trace8) == list(solutions(8))


def test_unsolvable_sizes_still_report_done():
    for size in (2, 3):
        events = full_trace(size)
        assert events[-1] == {"event": "done"}
        assert solution_boards(events) == []


# ------------------------------------------------------- input validation

@pytest.mark.parametrize("bad", [0, -1, 13, 100])
def test_open_stream_rejects_out_of_range_sizes(bad):
    with pytest.raises(ValueError):
        solver.open_stream(bad)


@pytest.mark.parametrize("bad", [True, 8.0, "8", None])
def test_open_stream_rejects_non_integers(bad):
    with pytest.raises(TypeError):
        solver.open_stream(bad)


def test_take_events_rejects_non_positive_limit():
    with pytest.raises(ValueError):
        solver.take_events(solver.open_stream(4), 0)
