"""SQLite connection, transactions and schema migrations.

One process, one connection, guarded by a re-entrant lock. SQLite is opened
in autocommit mode (``isolation_level=None``) and every multi-statement
operation runs in an explicit ``BEGIN IMMEDIATE`` ... ``COMMIT`` block, so an
interrupted operation leaves either the complete prior state or the complete
new state.

Durability settings (see README "Database"):

* ``journal_mode=WAL``    readers never block the writer; crash-safe.
* ``synchronous=FULL``    the WAL is fsynced at every commit, so a mutation
                          reported as successful survives power loss.
* ``foreign_keys=ON``     set on the connection (it is per-connection).
* ``busy_timeout``        wait, rather than fail, if another process (for
                          example the backup tool) holds the write lock.
"""

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

# ---- migrations ---------------------------------------------------------
# Append-only. Index i holds the statements that take user_version i -> i+1.
# Never edit an applied migration; add a new one.

MIGRATIONS: list[list[str]] = [
    [
        """CREATE TABLE users (
            id                  TEXT PRIMARY KEY,
            username            TEXT NOT NULL,
            username_key        TEXT NOT NULL UNIQUE,
            password_hash       TEXT NOT NULL,
            created_at          INTEGER NOT NULL,
            password_changed_at INTEGER NOT NULL,
            disabled            INTEGER NOT NULL DEFAULT 0 CHECK (disabled IN (0, 1))
        )""",
        # Only a SHA-256 of the opaque session ID is stored, never the ID.
        """CREATE TABLE sessions (
            id_hash      TEXT PRIMARY KEY,
            user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at   INTEGER NOT NULL,
            last_seen_at INTEGER NOT NULL,
            expires_at   INTEGER NOT NULL,
            revoked_at   INTEGER
        )""",
        "CREATE INDEX sessions_user ON sessions(user_id)",
        """CREATE TABLE throttle (
            key          TEXT PRIMARY KEY,
            failures     INTEGER NOT NULL,
            window_start INTEGER NOT NULL,
            locked_until INTEGER NOT NULL DEFAULT 0
        )""",
        "CREATE INDEX throttle_window ON throttle(window_start)",
        # seq gives creation order; (owner_id, name) is the per-account
        # uniqueness scope.
        """CREATE TABLE programs (
            seq         INTEGER PRIMARY KEY AUTOINCREMENT,
            id          TEXT NOT NULL UNIQUE,
            owner_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name        TEXT NOT NULL,
            source      TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL,
            revision    INTEGER NOT NULL CHECK (revision >= 1),
            UNIQUE (owner_id, name)
        )""",
        """CREATE TABLE collections (
            seq         INTEGER PRIMARY KEY AUTOINCREMENT,
            id          TEXT NOT NULL UNIQUE,
            owner_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name        TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL,
            revision    INTEGER NOT NULL CHECK (revision >= 1),
            UNIQUE (owner_id, name)
        )""",
        # Cases belong to a collection (and so to its owner) and keep order.
        """CREATE TABLE cases (
            collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
            position      INTEGER NOT NULL,
            id            TEXT NOT NULL,
            name          TEXT NOT NULL,
            source        TEXT NOT NULL,
            description   TEXT NOT NULL,
            expected_json TEXT NOT NULL,
            PRIMARY KEY (collection_id, position),
            UNIQUE (collection_id, id),
            UNIQUE (collection_id, name)
        )""",
        # Pagination snapshots, bound to the account that created them.
        """CREATE TABLE snapshots (
            token        TEXT PRIMARY KEY,
            owner_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            kind         TEXT NOT NULL,
            items_json   TEXT NOT NULL,
            created_at   INTEGER NOT NULL,
            last_used_at INTEGER NOT NULL
        )""",
        "CREATE INDEX snapshots_owner ON snapshots(owner_id, kind, last_used_at)",
    ],
]

SCHEMA_VERSION = len(MIGRATIONS)


class SchemaError(RuntimeError):
    pass


class Database:
    def __init__(self, path, *, synchronous="FULL"):
        self.path = str(path)
        self._lock = threading.RLock()
        self._depth = 0
        #: Test hook: called with no arguments right before COMMIT. Raising
        #: (or killing the process) here simulates a crash around commit.
        self.before_commit = None
        #: Test hook: called right after a successful COMMIT.
        self.after_commit = None
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            self.path, isolation_level=None, check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._conn.execute("PRAGMA journal_mode = WAL")
        if synchronous not in ("FULL", "EXTRA", "NORMAL"):
            raise ValueError("synchronous must be FULL, EXTRA or NORMAL")
        self._conn.execute(f"PRAGMA synchronous = {synchronous}")
        self.migrate()

    # ---- schema -------------------------------------------------------

    def schema_version(self) -> int:
        return self._conn.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self) -> None:
        with self._lock:
            current = self.schema_version()
            if current > SCHEMA_VERSION:
                raise SchemaError(
                    f"database schema {current} is newer than this application "
                    f"({SCHEMA_VERSION}); refusing to open it"
                )
            for version in range(current, SCHEMA_VERSION):
                with self.transaction() as conn:
                    for statement in MIGRATIONS[version]:
                        conn.execute(statement)
                    conn.execute(f"PRAGMA user_version = {version + 1}")

    # ---- access -------------------------------------------------------

    @contextmanager
    def transaction(self):
        """Re-entrant atomic block; yields the connection."""
        with self._lock:
            if self._depth:  # joined to the enclosing transaction
                self._depth += 1
                try:
                    yield self._conn
                finally:
                    self._depth -= 1
                return
            self._conn.execute("BEGIN IMMEDIATE")
            self._depth = 1
            try:
                yield self._conn
                if self.before_commit is not None:
                    self.before_commit()
                self._conn.execute("COMMIT")
                if self.after_commit is not None:
                    self.after_commit()
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass  # no transaction left (e.g. COMMIT itself failed)
                raise
            finally:
                self._depth = 0

    def execute(self, sql, params=()):
        with self._lock:
            return self._conn.execute(sql, params)

    def fetchone(self, sql, params=()):
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def fetchall(self, sql, params=()):
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def integrity_errors(self) -> list[str]:
        """Empty when ``integrity_check`` and ``foreign_key_check`` both pass."""
        with self._lock:
            problems = [
                row[0]
                for row in self._conn.execute("PRAGMA integrity_check")
                if row[0] != "ok"
            ]
            problems += [
                f"foreign key violation in {row[0]}"
                for row in self._conn.execute("PRAGMA foreign_key_check")
            ]
        return problems

    def close(self) -> None:
        with self._lock:
            self._conn.close()
