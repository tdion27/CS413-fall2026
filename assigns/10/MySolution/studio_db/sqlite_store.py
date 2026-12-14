"""Durable per-account library store on SQLite.

Every query is parameterized and filters on ``owner_id``. A record owned by
another account is indistinguishable from a missing one. Cases are stored
in their own table (ordered by ``position``) and are always written together
with their parent collection inside one transaction.
"""

import json
import secrets
import time

from .db import Database
from .errors import MAX_SNAPSHOTS
from .store import COLLECTION, PROGRAM, Store

SNAPSHOT_TTL_SECONDS = 15 * 60

_TABLE = {PROGRAM: "programs", COLLECTION: "collections"}


def _program(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "source": row["source"],
        "description": row["description"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "revision": row["revision"],
    }


def _collection(row, cases):
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "revision": row["revision"],
        "cases": cases,
    }


def _case(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "source": row["source"],
        "expected": json.loads(row["expected_json"]),
        "description": row["description"],
    }


class SqliteStore(Store):
    def __init__(self, db: Database, *, max_snapshots=MAX_SNAPSHOTS, clock=time.time):
        self._db = db
        self._max_snapshots = max_snapshots
        self._clock = clock

    def transaction(self):
        return self._db.transaction()

    # ---- reads --------------------------------------------------------

    def count(self, owner, kind):
        row = self._db.fetchone(
            f"SELECT COUNT(*) FROM {_TABLE[kind]} WHERE owner_id = ?", (owner,)
        )
        return row[0]

    def _cases_for(self, ids):
        by_collection = {i: [] for i in ids}
        for chunk_start in range(0, len(ids), 500):
            chunk = ids[chunk_start : chunk_start + 500]
            marks = ",".join("?" * len(chunk))
            rows = self._db.fetchall(
                f"SELECT * FROM cases WHERE collection_id IN ({marks}) "
                "ORDER BY collection_id, position",
                chunk,
            )
            for row in rows:
                by_collection[row["collection_id"]].append(_case(row))
        return by_collection

    def _build(self, kind, rows):
        if kind == PROGRAM:
            return [_program(r) for r in rows]
        cases = self._cases_for([r["id"] for r in rows])
        return [_collection(r, cases[r["id"]]) for r in rows]

    # Reads that touch several tables run in one transaction so a collection
    # and its cases are always a consistent snapshot.

    def get(self, owner, kind, record_id):
        with self._db.transaction():
            row = self._db.fetchone(
                f"SELECT * FROM {_TABLE[kind]} WHERE owner_id = ? AND id = ?",
                (owner, record_id),
            )
            return self._build(kind, [row])[0] if row else None

    def find_by_name(self, owner, kind, name):
        with self._db.transaction():
            row = self._db.fetchone(
                f"SELECT * FROM {_TABLE[kind]} WHERE owner_id = ? AND name = ?",
                (owner, name),
            )
            return self._build(kind, [row])[0] if row else None

    def all(self, owner, kind):
        with self._db.transaction():
            rows = self._db.fetchall(
                f"SELECT * FROM {_TABLE[kind]} WHERE owner_id = ? ORDER BY seq",
                (owner,),
            )
            return self._build(kind, rows)

    # ---- writes (callers wrap multi-step work in transaction()) --------

    def _write_cases(self, conn, collection):
        conn.execute("DELETE FROM cases WHERE collection_id = ?", (collection["id"],))
        conn.executemany(
            "INSERT INTO cases (collection_id, position, id, name, source,"
            " description, expected_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    collection["id"],
                    position,
                    case["id"],
                    case["name"],
                    case["source"],
                    case["description"],
                    json.dumps(case["expected"]),
                )
                for position, case in enumerate(collection["cases"])
            ],
        )

    def insert(self, owner, kind, record):
        with self._db.transaction() as conn:
            if kind == PROGRAM:
                conn.execute(
                    "INSERT INTO programs (id, owner_id, name, source, description,"
                    " created_at, updated_at, revision) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        record["id"],
                        owner,
                        record["name"],
                        record["source"],
                        record["description"],
                        record["created_at"],
                        record["updated_at"],
                        record["revision"],
                    ),
                )
            else:
                conn.execute(
                    "INSERT INTO collections (id, owner_id, name, description,"
                    " created_at, updated_at, revision) VALUES (?,?,?,?,?,?,?)",
                    (
                        record["id"],
                        owner,
                        record["name"],
                        record["description"],
                        record["created_at"],
                        record["updated_at"],
                        record["revision"],
                    ),
                )
                self._write_cases(conn, record)

    def replace(self, owner, kind, record):
        with self._db.transaction() as conn:
            if kind == PROGRAM:
                cursor = conn.execute(
                    "UPDATE programs SET name=?, source=?, description=?,"
                    " updated_at=?, revision=? WHERE owner_id=? AND id=?",
                    (
                        record["name"],
                        record["source"],
                        record["description"],
                        record["updated_at"],
                        record["revision"],
                        owner,
                        record["id"],
                    ),
                )
            else:
                cursor = conn.execute(
                    "UPDATE collections SET name=?, description=?, updated_at=?,"
                    " revision=? WHERE owner_id=? AND id=?",
                    (
                        record["name"],
                        record["description"],
                        record["updated_at"],
                        record["revision"],
                        owner,
                        record["id"],
                    ),
                )
            if cursor.rowcount != 1:
                raise KeyError(record["id"])
            if kind == COLLECTION:
                self._write_cases(conn, record)

    def delete(self, owner, kind, record_id):
        with self._db.transaction() as conn:  # cases go via ON DELETE CASCADE
            cursor = conn.execute(
                f"DELETE FROM {_TABLE[kind]} WHERE owner_id = ? AND id = ?",
                (owner, record_id),
            )
            return cursor.rowcount == 1

    # ---- pagination snapshots ----------------------------------------

    def save_snapshot(self, owner, kind, items):
        now = int(self._clock())
        token = secrets.token_urlsafe(16)
        with self._db.transaction() as conn:
            conn.execute(
                "DELETE FROM snapshots WHERE created_at < ?",
                (now - SNAPSHOT_TTL_SECONDS,),
            )
            conn.execute(
                "INSERT INTO snapshots (token, owner_id, kind, items_json,"
                " created_at, last_used_at) VALUES (?,?,?,?,?,?)",
                (token, owner, kind, json.dumps(items), now, now),
            )
            # Per-account cap; least recently used goes first.
            conn.execute(
                "DELETE FROM snapshots WHERE owner_id = ? AND token NOT IN ("
                " SELECT token FROM snapshots WHERE owner_id = ?"
                " ORDER BY last_used_at DESC, rowid DESC LIMIT ?)",
                (owner, owner, self._max_snapshots),
            )
        return token

    def load_snapshot(self, owner, kind, token):
        now = int(self._clock())
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT items_json FROM snapshots WHERE token = ? AND owner_id = ?"
                " AND kind = ? AND created_at >= ?",
                (token, owner, kind, now - SNAPSHOT_TTL_SECONDS),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE snapshots SET last_used_at = ? WHERE token = ?", (now, token)
            )
        return json.loads(row["items_json"])
