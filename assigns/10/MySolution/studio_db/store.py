"""Storage interface. The service depends only on this, so the backend is
replaceable.

Every operation takes the **owner's user ID first**. The owner is always the
server-validated account ID; a store never sees (or trusts) any identity that
came from a request body, query string or URL. A record belonging to another
owner behaves exactly like a record that does not exist.

Records are plain dicts. **Records handed to or returned from a store are
treated as immutable**: an update builds a new dict and calls ``replace``.

``kind`` is ``"program"`` or ``"collection"``. Iteration order is creation
order and never changes when a record is replaced.
"""

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager

PROGRAM = "program"
COLLECTION = "collection"


class Store(ABC):
    @abstractmethod
    def transaction(self) -> AbstractContextManager:
        """Context manager making a multi-step operation atomic.

        Re-entrant. Leaving the block normally commits; leaving it with an
        exception rolls everything back. A failed commit raises, so the
        caller can never report an uncommitted change as saved.
        """

    @abstractmethod
    def count(self, owner: str, kind: str) -> int: ...

    @abstractmethod
    def get(self, owner: str, kind: str, record_id: str) -> dict | None: ...

    @abstractmethod
    def find_by_name(self, owner: str, kind: str, name: str) -> dict | None: ...

    @abstractmethod
    def all(self, owner: str, kind: str) -> list[dict]:
        """Every record of ``kind`` owned by ``owner`` in creation order."""

    @abstractmethod
    def insert(self, owner: str, kind: str, record: dict) -> None: ...

    @abstractmethod
    def replace(self, owner: str, kind: str, record: dict) -> None:
        """Swap in a new version of an existing record, keeping its position."""

    @abstractmethod
    def delete(self, owner: str, kind: str, record_id: str) -> bool: ...

    @abstractmethod
    def save_snapshot(self, owner: str, kind: str, items: list[dict]) -> str:
        """Keep ``items`` for later pages; return an opaque token bound to
        ``owner``."""

    @abstractmethod
    def load_snapshot(self, owner: str, kind: str, token: str) -> list[dict] | None:
        """The saved items, or None if unknown, expired, evicted, of another
        kind, or owned by another account."""
