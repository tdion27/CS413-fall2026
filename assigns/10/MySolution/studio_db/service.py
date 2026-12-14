"""Business rules: uniqueness, revisions, preconditions, capacity, paging.

Every operation is scoped to ``owner``, the server-validated account ID.
Uniqueness, capacity limits, revisions and pagination snapshots are all
per account; another account's record is reported as not found.

No HTTP and no storage details here. Every public method is atomic: it takes
the store lock, computes the complete new record, and commits it with one
store call, so a failed operation changes nothing.

Order of checks for a mutation (see API.md section 5):
record/case missing (404) -> If-Match absent (428) -> malformed (400) ->
stale (409) -> body validation (400) -> duplicate name (409) -> capacity (409).
"""

import base64
import binascii
import secrets
from datetime import datetime, timezone

from . import validation
from .errors import (
    MAX_CASES_PER_COLLECTION,
    MAX_COLLECTIONS,
    MAX_PROGRAMS,
    capacity_limit,
    duplicate_name,
    invalid,
    not_found,
    revision_conflict,
)
from .store import COLLECTION, PROGRAM, Store

_LABEL = {PROGRAM: "program", COLLECTION: "collection"}
_MAX_RECORDS = {PROGRAM: MAX_PROGRAMS, COLLECTION: MAX_COLLECTIONS}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace(
        "+00:00", "Z"
    )


def _new_id() -> str:
    return secrets.token_urlsafe(8)


class Service:
    def __init__(self, store: Store, clock=_utc_now):
        self._store = store
        self._now = clock

    # ---- shared helpers -------------------------------------------------

    def _load(self, owner, kind, record_id):
        record = self._store.get(owner, kind, record_id)
        if record is None:
            raise not_found(f"No {_LABEL[kind]} with id {record_id!r}")
        return record

    @staticmethod
    def _check_precondition(record, if_match, what):
        expected = validation.parse_if_match(if_match)
        if expected != record["revision"]:
            raise revision_conflict(record["revision"], what)

    def _ensure_unique_name(self, owner, kind, name, own_id=None):
        other = self._store.find_by_name(owner, kind, name)
        if other is not None and other["id"] != own_id:
            raise duplicate_name(f"A {_LABEL[kind]} named {name!r} already exists")

    def _ensure_capacity(self, owner, kind):
        if self._store.count(owner, kind) >= _MAX_RECORDS[kind]:
            raise capacity_limit(
                f"At most {_MAX_RECORDS[kind]} {_LABEL[kind]}s can be stored"
            )

    # ---- programs -------------------------------------------------------

    def create_program(self, owner, body):
        data = validation.program_input(body)
        with self._store.transaction():
            self._ensure_unique_name(owner, PROGRAM, data["name"])
            self._ensure_capacity(owner, PROGRAM)
            now = self._now()
            record = {
                "id": _new_id(),
                **data,
                "created_at": now,
                "updated_at": now,
                "revision": 1,
            }
            self._store.insert(owner, PROGRAM, record)
            return record

    def get_program(self, owner, program_id):
        return self._load(owner, PROGRAM, program_id)

    def update_program(self, owner, program_id, if_match, body):
        with self._store.transaction():
            current = self._load(owner, PROGRAM, program_id)
            self._check_precondition(current, if_match, "program")
            data = validation.program_input(body)
            self._ensure_unique_name(owner, PROGRAM, data["name"], program_id)
            record = {
                **current,
                **data,
                "updated_at": self._now(),
                "revision": current["revision"] + 1,
            }
            self._store.replace(owner, PROGRAM, record)
            return record

    def delete_program(self, owner, program_id, if_match):
        with self._store.transaction():
            current = self._load(owner, PROGRAM, program_id)
            self._check_precondition(current, if_match, "program")
            self._store.delete(owner, PROGRAM, program_id)

    def list_programs(self, owner, limit, cursor):
        return self._list(owner, PROGRAM, limit, cursor)

    # ---- collections ----------------------------------------------------

    def create_collection(self, owner, body):
        data = validation.collection_input(body)
        with self._store.transaction():
            self._ensure_unique_name(owner, COLLECTION, data["name"])
            self._ensure_capacity(owner, COLLECTION)
            now = self._now()
            record = {
                "id": _new_id(),
                **data,
                "created_at": now,
                "updated_at": now,
                "revision": 1,
                "cases": [],
            }
            self._store.insert(owner, COLLECTION, record)
            return record

    def get_collection(self, owner, collection_id):
        return self._load(owner, COLLECTION, collection_id)

    def update_collection(self, owner, collection_id, if_match, body):
        with self._store.transaction():
            current = self._load(owner, COLLECTION, collection_id)
            self._check_precondition(current, if_match, "collection")
            data = validation.collection_input(body)
            self._ensure_unique_name(owner, COLLECTION, data["name"], collection_id)
            record = {
                **current,
                **data,  # name, description only; cases untouched
                "updated_at": self._now(),
                "revision": current["revision"] + 1,
            }
            self._store.replace(owner, COLLECTION, record)
            return record

    def delete_collection(self, owner, collection_id, if_match):
        with self._store.transaction():
            current = self._load(owner, COLLECTION, collection_id)
            self._check_precondition(current, if_match, "collection")
            self._store.delete(owner, COLLECTION, collection_id)  # cases go with it

    def list_collections(self, owner, limit, cursor):
        return self._list(owner, COLLECTION, limit, cursor)

    # ---- cases (mutations of the parent collection) ---------------------

    @staticmethod
    def _case_index(collection, case_id):
        for index, case in enumerate(collection["cases"]):
            if case["id"] == case_id:
                return index
        raise not_found(f"No case with id {case_id!r} in this collection")

    @staticmethod
    def _unique_case_name(cases, name, own_id=None):
        for case in cases:
            if case["name"] == name and case["id"] != own_id:
                raise duplicate_name(
                    f"A case named {name!r} already exists in this collection"
                )

    def _commit_cases(self, owner, current, cases):
        record = {
            **current,
            "cases": cases,
            "updated_at": self._now(),
            "revision": current["revision"] + 1,
        }
        self._store.replace(owner, COLLECTION, record)
        return record

    def add_case(self, owner, collection_id, if_match, body):
        with self._store.transaction():
            current = self._load(owner, COLLECTION, collection_id)
            self._check_precondition(current, if_match, "collection")
            data = validation.case_input(body)
            self._unique_case_name(current["cases"], data["name"])
            if len(current["cases"]) >= MAX_CASES_PER_COLLECTION:
                raise capacity_limit(
                    f"A collection holds at most {MAX_CASES_PER_COLLECTION} cases"
                )
            used = {case["id"] for case in current["cases"]}
            case_id = _new_id()
            while case_id in used:
                case_id = _new_id()
            return self._commit_cases(
                owner, current, [*current["cases"], {"id": case_id, **data}]
            )

    def update_case(self, owner, collection_id, case_id, if_match, body):
        with self._store.transaction():
            current = self._load(owner, COLLECTION, collection_id)
            index = self._case_index(current, case_id)
            self._check_precondition(current, if_match, "collection")
            data = validation.case_input(body)
            self._unique_case_name(current["cases"], data["name"], case_id)
            cases = list(current["cases"])
            cases[index] = {"id": case_id, **data}  # same ID, same position
            return self._commit_cases(owner, current, cases)

    def delete_case(self, owner, collection_id, case_id, if_match):
        with self._store.transaction():
            current = self._load(owner, COLLECTION, collection_id)
            index = self._case_index(current, case_id)
            self._check_precondition(current, if_match, "collection")
            cases = current["cases"][:index] + current["cases"][index + 1 :]
            return self._commit_cases(owner, current, cases)

    # ---- pagination -----------------------------------------------------

    @staticmethod
    def _encode_cursor(token, offset):
        raw = f"{token}.{offset}".encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    @staticmethod
    def _decode_cursor(cursor):
        try:
            padded = cursor + "=" * (-len(cursor) % 4)
            token, offset = base64.urlsafe_b64decode(padded.encode()).decode().rsplit(
                ".", 1
            )
            offset = int(offset)
        except (binascii.Error, UnicodeError, ValueError):
            raise invalid("cursor is not valid", field="cursor") from None
        if not token or offset < 1:
            raise invalid("cursor is not valid", field="cursor")
        return token, offset

    def _list(self, owner, kind, limit, cursor):
        """One page. ``limit`` is already an int; ``cursor`` a string or None.

        No cursor: capture a snapshot of the current records. With a cursor:
        read the same snapshot. A snapshot is only stored if a second page
        exists.
        """
        with self._store.transaction():
            token = None
            offset = 0
            if cursor is None:
                items = self._store.all(owner, kind)
            else:
                token, offset = self._decode_cursor(cursor)
                items = self._store.load_snapshot(owner, kind, token)
                if items is None or offset > len(items):
                    raise invalid(
                        "cursor is unknown or expired; restart from the first page",
                        field="cursor",
                    )
            page = items[offset : offset + limit]
            end = offset + len(page)
            next_cursor = None
            if end < len(items):
                if token is None:
                    token = self._store.save_snapshot(owner, kind, items)
                next_cursor = self._encode_cursor(token, end)
            return page, next_cursor
