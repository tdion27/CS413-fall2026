"""Account and session logic. No Flask, no HTTP: values in, values out."""

import secrets
import time
from dataclasses import dataclass

from studio_db.db import Database
from studio_db.errors import invalid

from . import errors
from .config import AuthConfig
from .csrf import CsrfManager
from .passwords import MAX_LENGTH, PasswordHasher, check_policy, normalize
from .repository import AuthRepository, DuplicateUsername
from .sessions import SessionInfo, SessionManager, hash_token
from .throttle import Policy, Throttle, make_key
from .usernames import parse_username, require_username


@dataclass(frozen=True)
class SignIn:
    session_id: str  # raw cookie value: goes to Set-Cookie only
    user_id: str
    username: str
    csrf_token: str


class AuthService:
    def __init__(self, db: Database, config: AuthConfig, clock=time.time):
        self._db = db
        self.config = config
        self._clock = clock
        self._repo = AuthRepository(db)
        self.sessions = SessionManager(self._repo, config, clock)
        self.csrf = CsrfManager(config.secret_key, clock, config.csrf_anonymous_ttl)
        self._throttle = Throttle(db, clock)
        self._hasher = PasswordHasher(
            time_cost=config.argon2_time_cost,
            memory_kib=config.argon2_memory_kib,
            parallelism=config.argon2_parallelism,
        )
        # Verified against for unknown users so that "no such user" costs the
        # same as "wrong password".
        self._dummy_hash = self._hasher.hash("timing-equalizer " + secrets.token_hex(8))
        self._repo.purge_sessions(int(clock()), config.idle_timeout)

    # ---- policies -----------------------------------------------------

    def _failure_policy(self, threshold):
        c = self.config
        return Policy(threshold, c.throttle_window, c.throttle_base_lock, c.throttle_max_lock)

    @staticmethod
    def _ip_key(scope, ip):
        return make_key(scope + ":ip", ip or "unknown")

    # ---- registration -------------------------------------------------

    def register(self, username, password, client_ip):
        """Create an account. Returns nothing either way: the HTTP layer
        sends the same acknowledgement whether the username was free or not.

        Format and password-policy failures are reported (they do not depend
        on whether the name is taken). The password is hashed before the
        uniqueness check so both outcomes cost the same time.
        """
        wait = self._throttle.hit(
            self._ip_key("register", client_ip), self.config.register_per_hour, 3600
        )
        if wait:
            raise errors.rate_limited(wait)
        display, key = require_username(username)
        normalized = check_policy(password, key)
        password_hash = self._hasher.hash(normalized)
        try:
            self._repo.create_user(
                "u_" + secrets.token_urlsafe(16),
                display,
                key,
                password_hash,
                int(self._clock()),
            )
        except DuplicateUsername:
            pass  # indistinguishable from success to the caller

    # ---- sign in / out ------------------------------------------------

    def _fail_login(self, keys):
        self._throttle.record_failure(keys)
        raise errors.invalid_credentials()

    def login(self, username, password, client_ip, previous_session_id=None):
        parsed = parse_username(username)
        key_basis = parsed[1] if parsed else str(username)[:64]
        user_key = make_key("login:user", key_basis)
        ip_key = self._ip_key("login", client_ip)
        wait = self._throttle.retry_after([user_key, ip_key])
        if wait:
            raise errors.rate_limited(wait)
        failure_keys = [
            (user_key, self._failure_policy(self.config.login_user_threshold)),
            (ip_key, self._failure_policy(self.config.login_ip_threshold)),
        ]
        if not isinstance(password, str) or len(password) > MAX_LENGTH:
            self._fail_login(failure_keys)  # rejected before hashing
        user = self._repo.user_by_key(parsed[1]) if parsed else None
        usable = user is not None and not user.disabled
        stored = user.password_hash if usable else self._dummy_hash
        verified = self._hasher.verify(stored, normalize(password))
        if not (usable and verified):
            self._fail_login(failure_keys)
        self._throttle.reset(user_key)
        now = int(self._clock())
        with self._db.transaction() as conn:
            if self._hasher.needs_rehash(user.password_hash):
                self._repo.set_password(
                    conn, user.id, self._hasher.hash(normalize(password)), now
                )
            if previous_session_id:  # session fixation: never reuse an old ID
                self._repo.revoke_session(conn, hash_token(previous_session_id), now)
            session_id = self.sessions.create(conn, user.id)
        return SignIn(
            session_id,
            user.id,
            user.username,
            self.csrf.session_token(hash_token(session_id)),
        )

    def logout(self, session: SessionInfo):
        with self._db.transaction() as conn:
            self._repo.revoke_session(conn, session.session_hash, int(self._clock()))

    def authenticate(self, session_id):
        return self.sessions.validate(session_id)

    def csrf_token_for(self, session: SessionInfo):
        return self.csrf.session_token(session.session_hash)

    # ---- password change ---------------------------------------------

    def change_password(self, session: SessionInfo, current, new, client_ip):
        user_key = make_key("password:user", session.user_id)
        ip_key = self._ip_key("password", client_ip)
        wait = self._throttle.retry_after([user_key, ip_key])
        if wait:
            raise errors.rate_limited(wait)
        if not isinstance(current, str):
            raise invalid("current_password must be a string", field="current_password")
        user = self._repo.user_by_id(session.user_id)
        policy = self._failure_policy(self.config.password_threshold)
        if (
            user is None
            or len(current) > MAX_LENGTH
            or not self._hasher.verify(user.password_hash, normalize(current))
        ):
            self._throttle.record_failure([(user_key, policy), (ip_key, policy)])
            raise errors.incorrect_password()
        normalized_new = check_policy(new, parse_username(user.username)[1])
        if normalized_new == normalize(current):
            raise invalid(
                "The new password must differ from the current one.", field="new_password"
            )
        new_hash = self._hasher.hash(normalized_new)
        self._throttle.reset(user_key)
        now = int(self._clock())
        with self._db.transaction() as conn:  # all-or-nothing
            self._repo.set_password(conn, user.id, new_hash, now)
            self._repo.revoke_user_sessions(conn, user.id, now)  # incl. current
            session_id = self.sessions.create(conn, user.id)
        return SignIn(
            session_id,
            user.id,
            user.username,
            self.csrf.session_token(hash_token(session_id)),
        )
