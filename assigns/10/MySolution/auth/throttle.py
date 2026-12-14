"""Failure throttling with bounded, self-healing lockouts.

State lives in the ``throttle`` table so it survives restarts. Keys are
SHA-256 digests (bounded length; the table never holds usernames or IPs).

Design points (see README "Rate limiting"):
* Two keys per login: the account (username) and the client address.
* A lock is temporary: ``base * 2**(over)`` seconds, capped at ``max_lock``.
* Requests made *while locked* are refused without counting, so an attacker
  cannot extend a lock by hammering it; it ends on schedule.
* Failure counts reset after ``window`` seconds of quiet, and a successful
  login clears the account key (not the address key, so an attacker cannot
  reset their own counter with an account they control).
"""

import hashlib
from dataclasses import dataclass

from studio_db.db import Database


@dataclass(frozen=True)
class Policy:
    threshold: int
    window: int
    base_lock: int
    max_lock: int


def make_key(scope: str, value: str) -> str:
    return scope + ":" + hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()


class Throttle:
    def __init__(self, db: Database, clock):
        self._db = db
        self._clock = clock

    def retry_after(self, keys) -> int:
        """Seconds until every key allows another attempt (0 if allowed)."""
        now = int(self._clock())
        wait = 0
        for key in keys:
            row = self._db.fetchone("SELECT locked_until FROM throttle WHERE key = ?", (key,))
            if row and row["locked_until"] > now:
                wait = max(wait, row["locked_until"] - now)
        return wait

    def record_failure(self, keys_with_policy):
        now = int(self._clock())
        with self._db.transaction() as conn:
            for key, policy in keys_with_policy:
                row = conn.execute(
                    "SELECT failures, window_start, locked_until FROM throttle WHERE key = ?",
                    (key,),
                ).fetchone()
                if row is None or now - row["window_start"] >= policy.window:
                    failures, start = 1, now
                else:
                    failures, start = row["failures"] + 1, row["window_start"]
                locked_until = row["locked_until"] if row else 0
                if failures >= policy.threshold:
                    over = min(failures - policy.threshold, 20)
                    lock = min(policy.base_lock * (2**over), policy.max_lock)
                    locked_until = max(locked_until, now + lock)
                conn.execute(
                    "INSERT INTO throttle (key, failures, window_start, locked_until)"
                    " VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE SET"
                    " failures = excluded.failures, window_start = excluded.window_start,"
                    " locked_until = excluded.locked_until",
                    (key, failures, start, locked_until),
                )
            # Housekeeping: forget keys that have been quiet for a day.
            conn.execute(
                "DELETE FROM throttle WHERE window_start < ? AND locked_until < ?",
                (now - 86400, now),
            )

    def reset(self, key):
        self._db.execute("DELETE FROM throttle WHERE key = ?", (key,))

    def hit(self, key, limit, window) -> int:
        """Count one attempt (success or not). Returns seconds to wait when
        the per-window ``limit`` is exceeded, else 0. Used for registration."""
        now = int(self._clock())
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT failures, window_start FROM throttle WHERE key = ?", (key,)
            ).fetchone()
            if row is None or now - row["window_start"] >= window:
                count, start = 0, now
            else:
                count, start = row["failures"], row["window_start"]
            if count >= limit:
                return max(1, start + window - now)  # refused; not counted
            conn.execute(
                "INSERT INTO throttle (key, failures, window_start, locked_until)"
                " VALUES (?,?,?,0) ON CONFLICT(key) DO UPDATE SET"
                " failures = excluded.failures, window_start = excluded.window_start",
                (key, count + 1, start),
            )
            return 0
