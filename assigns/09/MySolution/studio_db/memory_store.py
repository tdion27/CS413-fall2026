"""In-memory backend: ordinary dicts guarded by one re-entrant lock.

Nothing is written to disk; all data is lost when the process stops.
"""

import secrets
import threading
from collections import OrderedDict

from .errors import MAX_SNAPSHOTS
from .store import COLLECTION, PROGRAM, Store


class InMemoryStore(Store):
    def __init__(self, max_snapshots: int = MAX_SNAPSHOTS):
        self._lock = threading.RLock()
        # dicts keep insertion order, which is the required creation order
        self._records = {PROGRAM: {}, COLLECTION: {}}
        self._snapshots = OrderedDict()  # token -> (kind, items), LRU order
        self._max_snapshots = max_snapshots

    @property
    def lock(self):
        return self._lock

    def count(self, kind):
        with self._lock:
            return len(self._records[kind])

    def get(self, kind, record_id):
        with self._lock:
            return self._records[kind].get(record_id)

    def find_by_name(self, kind, name):
        with self._lock:
            for record in self._records[kind].values():
                if record["name"] == name:
                    return record
            return None

    def all(self, kind):
        with self._lock:
            return list(self._records[kind].values())

    def insert(self, kind, record):
        with self._lock:
            if record["id"] in self._records[kind]:
                raise KeyError(record["id"])
            self._records[kind][record["id"]] = record

    def replace(self, kind, record):
        with self._lock:
            if record["id"] not in self._records[kind]:
                raise KeyError(record["id"])
            self._records[kind][record["id"]] = record  # same key: position kept

    def delete(self, kind, record_id):
        with self._lock:
            return self._records[kind].pop(record_id, None) is not None

    def save_snapshot(self, kind, items):
        with self._lock:
            token = secrets.token_urlsafe(12)
            self._snapshots[token] = (kind, list(items))
            while len(self._snapshots) > self._max_snapshots:
                self._snapshots.popitem(last=False)  # drop least recently used
            return token

    def load_snapshot(self, kind, token):
        with self._lock:
            entry = self._snapshots.get(token)
            if entry is None or entry[0] != kind:
                return None
            self._snapshots.move_to_end(token)
            return entry[1]
