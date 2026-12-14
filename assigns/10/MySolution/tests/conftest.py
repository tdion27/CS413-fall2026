"""Fixtures. Test-only helpers (clearly marked) keep Argon2 cheap and let the
Assign09 suite run unchanged through an authenticated client."""

import pytest

from auth.config import AuthConfig
from studio_db.db import Database
from studio_host import create_studio_app

ORIGIN = "http://127.0.0.1:8000"
API = "/api/v1"
GOOD_PASSWORD = "correct battery staple horse 42"


def build_config(**overrides):
    """TEST-ONLY: minimal Argon2 cost and generous rate limits for speed."""
    base = dict(
        origins=(ORIGIN,),
        secret_key=b"t" * 32,
        argon2_time_cost=1,
        argon2_memory_kib=8,
        register_per_hour=10_000,
        login_user_threshold=10,
        login_ip_threshold=1_000,
    )
    base.update(overrides)
    return AuthConfig(**base)


class Clock:
    """TEST-ONLY controllable clock for expiry and throttle tests."""

    def __init__(self, now=1_700_000_000):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class Client:
    """Wraps Flask's test client: cookies are kept by the jar, while the
    Origin header and the CSRF token (read from the API, as the studio does)
    are attached to every request. ``csrf=False`` / ``origin=None`` let tests
    send deliberately bad requests."""

    def __init__(self, app):
        self.app = app
        self.raw = app.test_client()
        self.token = None

    # -- bootstrap / auth helpers (go through the real HTTP API) --
    def bootstrap(self):
        r = self.raw.get(f"{API}/auth/csrf", headers={"Origin": ORIGIN})
        assert r.status_code == 200, r.get_data(as_text=True)
        self.token = r.get_json()["csrf_token"]
        return self.token

    def register(self, username, password=GOOD_PASSWORD):
        self.bootstrap()
        return self.post(f"{API}/auth/register", json={"username": username, "password": password})

    def login(self, username, password=GOOD_PASSWORD):
        self.bootstrap()
        r = self.post(f"{API}/auth/login", json={"username": username, "password": password})
        if r.status_code == 200:
            self.token = r.get_json()["csrf_token"]
        return r

    def sign_up_and_in(self, username, password=GOOD_PASSWORD):
        assert self.register(username, password).status_code == 202
        r = self.login(username, password)
        assert r.status_code == 200, r.get_data(as_text=True)
        return r

    # -- requests --
    def _headers(self, headers, csrf, origin):
        merged = dict(headers or {})
        if origin and "Origin" not in merged:
            merged["Origin"] = origin
        if csrf and self.token and "X-CSRF-Token" not in merged:
            merged["X-CSRF-Token"] = self.token
        return merged

    def open(self, method, path, *, headers=None, csrf=True, origin=ORIGIN, **kw):
        return self.raw.open(path, method=method, headers=self._headers(headers, csrf, origin), **kw)

    def get(self, path, **kw):
        return self.open("GET", path, **kw)

    def post(self, path, **kw):
        return self.open("POST", path, **kw)

    def put(self, path, **kw):
        return self.open("PUT", path, **kw)

    def delete(self, path, **kw):
        return self.open("DELETE", path, **kw)

    def clone(self):
        """Another request thread of the same browser: same cookies and token."""
        other = Client(self.app)
        for cookie in self.raw._cookies.values():
            other.raw.set_cookie(cookie.key, cookie.value)
        other.token = self.token
        return other

    def patch(self, path, **kw):
        return self.open("PATCH", path, **kw)

    def cookie(self, name):
        cookie = self.raw.get_cookie(name)
        return cookie.value if cookie else None


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "studio.sqlite3")
    yield database
    database.close()


@pytest.fixture
def config():
    return build_config()


@pytest.fixture
def app(db, config, clock):
    return create_studio_app(db, config, clock=clock)


@pytest.fixture
def new_client(app):
    """Factory for independent browsers (separate cookie jars)."""
    return lambda: Client(app)


@pytest.fixture
def client(new_client):
    """A browser signed in as 'alice'."""
    c = new_client()
    c.sign_up_and_in("alice")
    return c
