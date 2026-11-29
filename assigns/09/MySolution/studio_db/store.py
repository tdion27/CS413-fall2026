"""Storage interface. The service depends only on this, so the backend is
replaceable.

Records are plain dicts. **Records handed to or returned from a store are
treated as immutable**: an update builds a new dict and calls ``replace``.
That lets list snapshots hold references instead of deep copies.

``kind`` is ``"program"`` or ``"collection"``. Iteration order is creation
order and never changes when a record is replaced.
"""

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager

PROGRAM = "program"
COLLECTION = "collection"


class Store(ABC):
    @property
    @abstractmethod
    def lock(self) -> AbstractContextManager:
        """Context manager making a multi-step operation atomic. Re-entrant."""

    @abstractmethod
    def count(self, kind: str) -> int: ...

    @abstractmethod
    def get(self, kind: str, record_id: str) -> dict | None: ...

    @abstractmethod
    def find_by_name(self, kind: str, name: str) -> dict | None: ...

    @abstractmethod
    def all(self, kind: str) -> list[dict]:
        """Every record of ``kind`` in creation order (a new list)."""

    @abstractmethod
    def insert(self, kind: str, record: dict) -> None: ...

    @abstractmethod
    def replace(self, kind: str, record: dict) -> None:
        """Swap in a new version of an existing record, keeping its position."""

    @abstractmethod
    def delete(self, kind: str, record_id: str) -> bool: ...

    @abstractmethod
    def save_snapshot(self, kind: str, items: list[dict]) -> str:
        """Keep ``items`` for later pages; return an opaque token."""

    @abstractmethod
    def load_snapshot(self, kind: str, token: str) -> list[dict] | None:
        """The saved items, or None if unknown, evicted or of another kind."""
