"""Server-managed sessions.

The browser holds an opaque random identifier (256 bits) in an HttpOnly
cookie. The database stores only its SHA-256, plus account ID, timestamps
and revocation state, so a leaked database (or backup) cannot be turned
back into a usable cookie.
"""

import hashlib
import secrets
from dataclasses import dataclass

from .config import AuthConfig
from .repository import AuthRepository

_MAX_COOKIE_LENGTH = 128
_TOUCH_INTERVAL = 30  # seconds; avoids a write on every request


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True)
class SessionInfo:
    session_hash: str
    user_id: str
    username: str


class SessionManager:
    def __init__(self, repo: AuthRepository, config: AuthConfig, clock):
        self._repo = repo
        self._cfg = config
        self._clock = clock

    def create(self, conn, user_id):
        """Insert a new session inside the caller's transaction; return the
        raw identifier (shown to the browser exactly once)."""
        raw = secrets.token_urlsafe(32)
        now = int(self._clock())
        self._repo.insert_session(
            conn, hash_token(raw), user_id, now, now + self._cfg.absolute_timeout
        )
        return raw

    def validate(self, raw):
        """SessionInfo for a live session, else None (missing, malformed,
        unknown, revoked, idle- or absolute-expired, or disabled account)."""
        if not raw or len(raw) > _MAX_COOKIE_LENGTH:
            return None
        id_hash = hash_token(raw)
        row = self._repo.session_with_user(id_hash)
        if row is None or row["revoked_at"] is not None or row["disabled"]:
            return None
        now = int(self._clock())
        if now >= row["expires_at"] or now - row["last_seen_at"] >= self._cfg.idle_timeout:
            return None
        if now - row["last_seen_at"] >= _TOUCH_INTERVAL:
            self._repo.touch_session(id_hash, now)
        return SessionInfo(id_hash, row["user_id"], row["username"])
