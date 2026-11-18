"""Independent, direct-style reference used only to check the LAMBDA3 solver."""

KNOWN_COUNTS = {1: 1, 2: 0, 3: 0, 4: 2, 5: 10, 6: 4, 7: 40, 8: 92, 9: 352, 10: 724}


def attacks(column: int, row: int, board: list[int]) -> bool:
    """Does a queen at (row, column) attack any queen in board (index = row)?"""
    return any(
        c == column or abs(c - column) == abs(r - row) for r, c in enumerate(board)
    )


def solutions(size: int, board: list[int] | None = None):
    """All solutions in lexicographic (= depth-first, left-to-right) order."""
    board = board or []
    if len(board) == size:
        yield tuple(board)
        return
    for column in range(size):
        if not attacks(column, len(board), board):
            yield from solutions(size, board + [column])


def replay_trace(size: int, events: list[dict]) -> list[tuple[int, ...]]:
    """Replay a complete event trace against an independent model of the search
    and return the solutions it reports. Raises AssertionError at the first
    event that does not match the model."""
    board: list[int] = []        # partial board the model currently holds
    next_column = [0]            # next column to try, per row (stack of rows)
    pending = None               # the candidate currently under consideration
    found = []
    for index, event in enumerate(events):
        kind = event["event"]
        where = f"event #{index} {event}"
        if kind == "try":
            row, column = len(board), next_column[-1]
            assert (event["row"], event["column"]) == (row, column), where
            assert event["board"] == board, where
            assert row < size and column < size, where
            pending = (column, row)
        elif kind == "place":
            assert pending == (event["column"], event["row"]), where
            assert not attacks(event["column"], event["row"], board), where
            board = board + [event["column"]]
            assert event["board"] == board, where
            next_column[-1] += 1
            next_column.append(0)
            pending = None
            if len(board) == size:
                pass  # a solution event must come next
        elif kind == "reject":
            assert pending == (event["column"], event["row"]), where
            assert event["board"] == board, where
            assert attacks(event["column"], event["row"], board), where
            next_column[-1] += 1
            pending = None
        elif kind == "solution":
            assert len(board) == size, where
            assert event["board"] == board, where
            found.append(tuple(board))
        elif kind == "backtrack":
            # The branch placed at (column,row) failed or finished; restore.
            assert len(board) == event["row"] + 1, where
            assert board[-1] == event["column"], where
            board = board[:-1]
            assert event["board"] == board, where
            next_column.pop()
        elif kind == "done":
            assert index == len(events) - 1, where
            assert board == [], where
        else:
            raise AssertionError(f"unknown event {where}")
    return found
