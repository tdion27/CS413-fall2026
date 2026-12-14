"""Authentication settings. Secrets come from the environment, never from code."""

import os
import secrets
from dataclasses import dataclass, field
from urllib.parse import urlsplit

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class AuthConfig:
    #: Exact origins (scheme://host[:port]) allowed on unsafe requests.
    origins: tuple = ("http://127.0.0.1:8000", "http://localhost:8000")
    #: Secret for CSRF tokens. Random per process unless STUDIO_SECRET_KEY is set;
    #: it is never stored in the database or in backups.
    secret_key: bytes = field(default_factory=lambda: secrets.token_bytes(32), repr=False)
    idle_timeout: int = 30 * 60
    absolute_timeout: int = 12 * 60 * 60
    csrf_anonymous_ttl: int = 60 * 60
    # Argon2id (OWASP minimum: 19 MiB, 2 iterations, 1 lane).
    argon2_time_cost: int = 2
    argon2_memory_kib: int = 19 * 1024
    argon2_parallelism: int = 1
    # Throttling (see README "Rate limiting").
    login_user_threshold: int = 10
    login_ip_threshold: int = 30
    password_threshold: int = 5
    throttle_window: int = 15 * 60
    throttle_base_lock: int = 30
    throttle_max_lock: int = 15 * 60
    register_per_hour: int = 10

    def __post_init__(self):
        if not self.origins:
            raise ConfigError("at least one allowed origin is required")
        secure = {urlsplit(o).scheme == "https" for o in self.origins}
        if len(secure) != 1:
            raise ConfigError("origins must be all https or all loopback http")
        for origin in self.origins:
            parts = urlsplit(origin)
            if parts.scheme not in ("http", "https") or not parts.hostname:
                raise ConfigError(f"invalid origin: {origin!r}")
            if parts.path or parts.query or parts.fragment:
                raise ConfigError(f"origin must not have a path: {origin!r}")
            if parts.scheme == "http" and parts.hostname not in LOOPBACK_HOSTS:
                raise ConfigError(
                    "plain http is only allowed for loopback origins; "
                    f"use https for {origin!r}"
                )
        if len(self.secret_key) < 32:
            raise ConfigError("secret key must be at least 32 bytes")

    @property
    def secure_cookies(self) -> bool:
        return urlsplit(self.origins[0]).scheme == "https"

    @property
    def session_cookie(self) -> str:
        # __Host- requires Secure, Path=/ and no Domain; browsers enforce it.
        return "__Host-session" if self.secure_cookies else "session"

    @property
    def csrf_cookie(self) -> str:
        return "__Host-csrf" if self.secure_cookies else "csrf"

    @classmethod
    def from_env(cls, env=None, default_origins=None):
        env = os.environ if env is None else env
        kwargs = {}
        raw = env.get("STUDIO_ORIGINS")
        if raw:
            kwargs["origins"] = tuple(o.strip().rstrip("/") for o in raw.split(",") if o.strip())
        elif default_origins:
            kwargs["origins"] = tuple(default_origins)
        key = env.get("STUDIO_SECRET_KEY")
        if key:
            kwargs["secret_key"] = key.encode()
        for name, attr in (
            ("STUDIO_IDLE_TIMEOUT", "idle_timeout"),
            ("STUDIO_ABSOLUTE_TIMEOUT", "absolute_timeout"),
            ("STUDIO_ARGON2_MEMORY_KIB", "argon2_memory_kib"),
            ("STUDIO_ARGON2_TIME_COST", "argon2_time_cost"),
            ("STUDIO_REGISTER_PER_HOUR", "register_per_hour"),
        ):
            if env.get(name):
                try:
                    kwargs[attr] = int(env[name])
                except ValueError:
                    raise ConfigError(f"{name} must be an integer") from None
        return cls(**kwargs)
