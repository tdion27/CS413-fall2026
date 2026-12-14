"""SQL for accounts and sessions. Parameterized statements only."""

import sqlite3
from dataclasses import dataclass

from studio_db.db import Database


class DuplicateUsername(Exception):
    pass


@dataclass(frozen=True)
class User:
    id: str
    username: str
    password_hash: str
    disabled: bool


def _user(row):
    if row is None:
        return None
    return User(row["id"], row["username"], row["password_hash"], bool(row["disabled"]))


class AuthRepository:
    def __init__(self, db: Database):
        self._db = db

    # ---- users --------------------------------------------------------

    def create_user(self, user_id, username, username_key, password_hash, now):
        try:
            self._db.execute(
                "INSERT INTO users (id, username, username_key, password_hash,"
                " created_at, password_changed_at) VALUES (?,?,?,?,?,?)",
                (user_id, username, username_key, password_hash, now, now),
            )
        except sqlite3.IntegrityError:
            raise DuplicateUsername from None

    def user_by_key(self, username_key):
        return _user(
            self._db.fetchone("SELECT * FROM users WHERE username_key = ?", (username_key,))
        )

    def user_by_id(self, user_id):
        return _user(self._db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,)))

    def set_password(self, conn, user_id, password_hash, now):
        conn.execute(
            "UPDATE users SET password_hash = ?, password_changed_at = ? WHERE id = ?",
            (password_hash, now, user_id),
        )

    # ---- sessions -----------------------------------------------------

    def insert_session(self, conn, id_hash, user_id, now, expires_at):
        conn.execute(
            "INSERT INTO sessions (id_hash, user_id, created_at, last_seen_at,"
            " expires_at) VALUES (?,?,?,?,?)",
            (id_hash, user_id, now, now, expires_at),
        )

    def session_with_user(self, id_hash):
        return self._db.fetchone(
            "SELECT s.id_hash, s.user_id, s.created_at, s.last_seen_at,"
            " s.expires_at, s.revoked_at, u.username, u.disabled"
            " FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.id_hash = ?",
            (id_hash,),
        )

    def touch_session(self, id_hash, now):
        self._db.execute(
            "UPDATE sessions SET last_seen_at = ? WHERE id_hash = ?", (now, id_hash)
        )

    def revoke_session(self, conn, id_hash, now):
        conn.execute(
            "UPDATE sessions SET revoked_at = ? WHERE id_hash = ? AND revoked_at IS NULL",
            (now, id_hash),
        )

    def revoke_user_sessions(self, conn, user_id, now):
        conn.execute(
            "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
            (now, user_id),
        )

    def purge_sessions(self, now, idle_timeout):
        """Delete sessions that can never be valid again."""
        self._db.execute(
            "DELETE FROM sessions WHERE revoked_at IS NOT NULL"
            " OR expires_at <= ? OR last_seen_at <= ?",
            (now, now - idle_timeout),
        )
