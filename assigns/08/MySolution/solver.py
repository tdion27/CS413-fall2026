"""Python adapter for the LAMBDA3 N-Queens solver (queens.lam).

This module is the only place that knows how to run the solver. It knows
nothing about HTTP or JSON-RPC. Its job:

* load queens.lam once, parse and type-check it, and evaluate its declarations;
* open a stream for a board size (constructing it does no search);
* force a bounded number of stream cells and decode each event tuple into a
  plain dict of ints and lists of ints. No interpreter value (closure,
  environment, lazy cell) ever leaves this module.

Streams are opaque to callers: treat the value returned by open_stream() /
take_events() as a token to hand back to take_events().

No source text from outside this package is ever evaluated by the service.
evaluate_expression() / stream_from_expression() exist for the test suite and
take source written in the repository.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import lambda_path  # noqa: F401  (puts LAMBDA3/ on sys.path)
import lambda3 as L

QUEENS_LAM = Path(__file__).resolve().parent / "queens.lam"

# The solver itself works for any positive size; the RPC layer narrows this to
# 4..10 (see jsonrpc.py).
MIN_SIZE = 1
MAX_SIZE = 12

# Event kind codes used inside queens.lam.
KIND_NAMES = ("try", "place", "reject", "backtrack", "solution", "done")
EVENTS_WITH_POSITION = ("try", "place", "reject", "backtrack")

EVENT_TYPE = "(sint, sint, sint, List[sint])"
STREAM_TYPE = f"Lazy[Stcn[{EVENT_TYPE}]]"


class Program:
    """The type-checked, evaluated declarations of queens.lam."""

    def __init__(self, source: str):
        self.declarations = L.d0cls_parse(source)
        L.d0cls_typecheck(self.declarations)
        # Type-check once, at load time, that the entry point has the shape the
        # adapter relies on.
        entry_type = L.format_type(
            L.d0exp_typecheck(L.D0Elets(self.declarations, L.D0Evar("queens_stream")))
        )
        expected = f"sint -> {STREAM_TYPE}"
        if entry_type != expected:
            raise TypeError(f"queens_stream has type {entry_type}, expected {expected}")
        self.queens_stream = L.d0exp_evaluate(
            L.D0Elets(self.declarations, L.D0Evar("queens_stream"))
        )

    def with_declarations(self, body_source: str) -> L.D0Elets:
        """`let <queens.lam declarations> in <body> end` for repository-written
        test expressions."""
        return L.D0Elets(self.declarations, L.d0exp_parse(body_source))


@lru_cache(maxsize=1)
def program() -> Program:
    return Program(QUEENS_LAM.read_text())


# ------------------------------------------------------------------ streams

def open_stream(size: int):
    """Return a fresh event stream for a size x size board.

    Constructing the stream evaluates one function call that builds a single
    suspended cell; no safety check runs and no event is computed.
    """
    if isinstance(size, bool) or not isinstance(size, int):
        raise TypeError("size must be an int")
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"size must be between {MIN_SIZE} and {MAX_SIZE}")
    env = L.ENVcns("f", program().queens_stream, L.ENVnil())
    return L.d0exp_evaluate(L.D0Eapp(L.D0Evar("f"), L.D0Eint(size)), env)


_FORCE = L.D0Eop1("lazy_eval", L.D0Evar("s"))


def _force(stream):
    """Force one stream cell: run exactly one thunk. Returns the Stcn value."""
    return L.d0exp_evaluate(_FORCE, L.ENVcns("s", stream, L.ENVnil()))


def _board_to_row_order(board_value) -> list[int]:
    """Decode a newest-first LAMBDA List[sint] into a row-ordered Python list."""
    columns = []
    items = board_value.arg1
    while isinstance(items, L.fnlist_cons):
        columns.append(items.arg1.arg1)
        items = items.arg2
    columns.reverse()
    return columns


def decode_event(value) -> dict:
    """Event tuple -> plain dict. Raises ValueError on an unexpected shape."""
    if not isinstance(value, L.D0Vtupl) or len(value.arg1) != 4:
        raise ValueError("malformed event")
    kind_value, column, row, board = value.arg1
    kind = kind_value.arg1
    if not 0 <= kind < len(KIND_NAMES):
        raise ValueError(f"unknown event kind {kind}")
    name = KIND_NAMES[kind]
    board_list = _board_to_row_order(board)
    if name in EVENTS_WITH_POSITION:
        return {"event": name, "column": column.arg1, "row": row.arg1, "board": board_list}
    if name == "solution":
        return {"event": name, "board": board_list}
    return {"event": name}


def next_event(stream):
    """Force one cell. Returns (event, tail), or (None, None) for an empty
    stream. The tail is returned unforced."""
    node = _force(stream)
    if not node.is_cons:
        return None, None
    return decode_event(node.head), node.tail


def take_events(stream, limit: int):
    """Force at most `limit` cells.

    Returns (events, rest, finished). `rest` is the unforced stream to pass to
    the next call, or None when finished. The `done` event is the last event of
    the stream, so after returning it the tail is NOT forced.
    """
    if limit < 1:
        raise ValueError("limit must be at least 1")
    events: list[dict] = []
    while len(events) < limit:
        event, stream = next_event(stream)
        if event is None:  # defensive: stream ended without `done`
            return events, None, True
        events.append(event)
        if event["event"] == "done":
            return events, None, True
    return events, stream, False


# ------------------------------------------------- helpers for the test suite

def evaluate_expression(source: str) -> str:
    """Type-check and evaluate an expression written in the context of the
    queens.lam declarations; return the formatted value."""
    expression = program().with_declarations(source)
    L.d0exp_typecheck(expression)
    return L.d0val_format(L.d0exp_evaluate(expression))


def stream_from_expression(source: str):
    """Evaluate an expression of stream type in the context of queens.lam and
    return the (unforced) stream, for take_events()."""
    expression = program().with_declarations(source)
    stream_type = L.format_type(L.d0exp_typecheck(expression))
    if stream_type != STREAM_TYPE:
        raise TypeError(f"expected {STREAM_TYPE}, got {stream_type}")
    return L.d0exp_evaluate(expression)
