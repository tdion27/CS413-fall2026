"""Process-local table of open event streams.

Maps an unguessable stream ID to the *current* lazy stream of a running
N-Queens search. Each `next` forces a bounded number of cells and replaces the
stored stream with the unforced tail after the last event returned.

This module knows nothing about HTTP or JSON-RPC. It raises ordinary Python
exceptions that the RPC layer maps to error codes:

    ValueError        bad size or limit (RPC: -32602)
    UnknownStream     unknown, closed, or expired ID (RPC: -32020)
    TooManyStreams    open-stream cap reached (RPC: -32021)

Lifetime rules (see DESIGN.md section 7):

* A stream expires after `ttl` seconds without an open/next on it. Expiry is
  checked against an injectable clock whenever the table is touched; there is
  no background thread. An expired ID is indistinguishable from an unknown one.
* When the final `done` event is returned the lazy stream is dropped at once,
  releasing the chain of continuations. A small marker stays, so that further
  `next` calls return ({events: [], done: true}) until the ID is closed or
  expires.
* The cap counts every entry, including exhausted markers, until it is closed
  or expires.
* If forcing a stream raises, the stream is removed (it may be half-advanced)
  and the exception propagates.
* Each stream has its own lock held while forcing and replacing the stored
  value, so concurrent requests on one stream cannot interleave or skip a
  cell. A table lock guards the dictionary.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field

import solver

MIN_SIZE = 4
MAX_SIZE = 10
MIN_LIMIT = 1
MAX_LIMIT = 32
DEFAULT_TTL_SECONDS = 300.0
DEFAULT_MAX_STREAMS = 64


class UnknownStream(Exception):
    """The stream ID was never issued, was closed, or has expired."""


class TooManyStreams(Exception):
    """The open-stream cap has been reached."""


@dataclass
class _Entry:
    size: int
    stream: object | None          # unforced lazy stream; None once exhausted
    last_used: float
    lock: threading.Lock = field(default_factory=threading.Lock)
    removed: bool = False          # set under the table lock when dropped


class StreamTable:
    def __init__(
        self,
        ttl: float = DEFAULT_TTL_SECONDS,
        max_streams: int = DEFAULT_MAX_STREAMS,
        clock=time.monotonic,
        open_stream=solver.open_stream,
        take_events=solver.take_events,
    ):
        if ttl <= 0 or max_streams < 1:
            raise ValueError("ttl must be positive and max_streams at least 1")
        self.ttl = ttl
        self.max_streams = max_streams
        self._clock = clock
        self._open_stream = open_stream
        self._take_events = take_events
        self._entries: dict[str, _Entry] = {}
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- public

    def open(self, size: int) -> tuple[str, int]:
        """Create a fresh search and return (stream_id, size). Forces nothing."""
        _check_int(size, "size", MIN_SIZE, MAX_SIZE)
        with self._lock:
            self._sweep_locked()
            if len(self._entries) >= self.max_streams:
                raise TooManyStreams(f"at most {self.max_streams} streams may be open")
            # Building the stream only allocates a suspended cell.
            stream = self._open_stream(size)
            stream_id = str(uuid.uuid4())
            self._entries[stream_id] = _Entry(size, stream, self._clock())
        return stream_id, size

    def next(self, stream_id: str, limit: int = 1) -> tuple[list[dict], bool]:
        """Force at most `limit` events. Returns (events, done)."""
        _check_int(limit, "limit", MIN_LIMIT, MAX_LIMIT)
        entry = self._acquire(stream_id)
        try:
            if entry.stream is None:  # exhausted earlier
                events, done = [], True
            else:
                try:
                    events, rest, done = self._take_events(entry.stream, limit)
                except BaseException:
                    # May be half-advanced: never reuse it.
                    self._remove(stream_id, entry)
                    raise
                entry.stream = None if done else rest
            entry.last_used = self._clock()
            return events, done
        finally:
            entry.lock.release()

    def close(self, stream_id: str) -> None:
        """Remove the stream. Closing an unknown/closed/expired ID is an error."""
        with self._lock:
            self._sweep_locked()
            entry = self._entries.pop(stream_id, None) if _is_id(stream_id) else None
            if entry is None:
                raise UnknownStream(stream_id)
            entry.removed = True

    def sweep(self) -> int:
        """Drop expired streams now; return how many were dropped."""
        with self._lock:
            return self._sweep_locked()

    def __len__(self) -> int:
        with self._lock:
            self._sweep_locked()
            return len(self._entries)

    def __contains__(self, stream_id) -> bool:
        with self._lock:
            self._sweep_locked()
            return _is_id(stream_id) and stream_id in self._entries

    # --------------------------------------------------------------- private

    def _acquire(self, stream_id: str) -> _Entry:
        """Look up a live entry and return it with its lock held."""
        while True:
            with self._lock:
                self._sweep_locked()
                entry = self._entries.get(stream_id) if _is_id(stream_id) else None
                if entry is None:
                    raise UnknownStream(stream_id)
                entry.last_used = self._clock()  # in use: do not let it expire
            entry.lock.acquire()
            if not entry.removed:
                return entry
            entry.lock.release()  # closed/expired while we waited: look again

    def _remove(self, stream_id: str, entry: _Entry) -> None:
        with self._lock:
            if self._entries.get(stream_id) is entry:
                del self._entries[stream_id]
            entry.removed = True

    def _sweep_locked(self) -> int:
        now = self._clock()
        dead = [
            stream_id
            for stream_id, entry in self._entries.items()
            if now - entry.last_used > self.ttl and not entry.lock.locked()
        ]
        for stream_id in dead:
            self._entries.pop(stream_id).removed = True
        return len(dead)


def _is_id(value) -> bool:
    return isinstance(value, str)


def _check_int(value, name: str, low: int, high: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
