"""Accounts, passwords, sessions, CSRF, throttling (steps 1-3 coverage)."""

import logging

import pytest

from conftest import API, GOOD_PASSWORD, ORIGIN, Client, build_config
from auth.passwords import PasswordHasher, check_policy
from studio_host import create_studio_app

SESSION_COOKIE = "session"  # unprefixed: the test origin is http loopback


def err(r):
    return r.get_json()["error"]


# ---- registration and usernames ------------------------------------------

def test_register_is_a_generic_acknowledgement(new_client):
    c = new_client()
    first = c.register("Alice_01")
    second = c.register("alice_01")  # same name, different case
    assert first.status_code == second.status_code == 202
    assert first.get_json() == second.get_json()


def test_duplicate_username_keeps_the_original_password(new_client):
    c = new_client()
    c.register("carol", GOOD_PASSWORD)
    c.register("CAROL", "a completely different passphrase 99")
    assert c.login("carol", GOOD_PASSWORD).status_code == 200
    assert new_client().login("carol", "a completely different passphrase 99").status_code == 401


@pytest.mark.parametrize("name", ["ab", "x" * 33, "-lead", "_lead", "sp ace", "ünï", "a\nb", "", None, 5])
def test_bad_usernames_rejected(new_client, name):
    r = new_client().register(name)
    assert r.status_code == 400 and err(r)["field"] == "username"


def test_username_is_trimmed(new_client):
    c = new_client()
    assert c.register("  dave  ").status_code == 202
    assert c.login("DAVE").status_code == 200


def test_user_id_is_opaque_and_not_the_username(client):
    me = client.get(f"{API}/auth/me").get_json()["user"]
    assert set(me) == {"id", "username"}
    assert me["username"] == "alice" and me["id"] != "alice"


# ---- password policy ------------------------------------------------------

def test_password_length_bounds_in_code_points():
    with pytest.raises(Exception):
        check_policy("a" * 14)
    assert check_policy("ab1 cd2 ef3 gh4 j")  # exactly 15 incl. spaces
    assert len(check_policy("é" * 15 + "z1")) == 17
    check_policy("".join(f"w{i:03d}-" for i in range(52))[:256])  # 256 accepted
    with pytest.raises(Exception):
        check_policy("".join(f"w{i:03d}-" for i in range(52))[:256] + "x")


def test_64_plus_characters_are_not_truncated(new_client):
    c = new_client()
    long_pw = "pQ7!" * 20 + "tail-A"  # 86 chars
    assert c.register("erin", long_pw).status_code == 202
    assert c.login("erin", long_pw).status_code == 200
    assert new_client().login("erin", long_pw[:64]).status_code == 401


def test_oversize_password_rejected_before_hashing(new_client, monkeypatch):
    called = []
    monkeypatch.setattr(PasswordHasher, "hash", lambda *a: called.append(1))
    r = new_client().register("frank", "z" * 257)
    assert r.status_code == 400 and not called


@pytest.mark.parametrize("pw", ["password" * 3, "Pass Word-Pass Word-123", "qwertyuiopasdfghjkl", "aaaaaaaaaaaaaaaaaaaa", "1234567890123456", "lambdastudio is great"])
def test_blocklisted_passwords_rejected_with_message(new_client, pw):
    r = new_client().register("grace", pw)
    assert r.status_code == 400 and err(r)["field"] == "password"
    assert "Choose a longer" in err(r)["message"]


def test_password_containing_username_rejected(new_client):
    r = new_client().register("heidi_h", "my name is heidi_h forever ok")
    assert r.status_code == 400 and "username" in err(r)["message"]


def test_no_composition_rules_and_unicode_and_spaces_accepted(new_client):
    c = new_client()
    assert c.register("ivan", "всё хорошо, спасибо тебе").status_code == 202
    assert c.login("ivan", "всё хорошо, спасибо тебе").status_code == 200


def test_nfc_normalization_before_hashing(new_client):
    composed = "café au lait chaud!!"
    decomposed = "café au lait chaud!!"
    c = new_client()
    c.register("judy", composed)
    assert c.login("judy", decomposed).status_code == 200


# ---- login ---------------------------------------------------------------

def test_wrong_password_and_unknown_user_are_indistinguishable(new_client):
    new_client().register("kim")
    a = new_client().login("kim", "wrong password entirely 123")
    b = new_client().login("nosuchuser", "wrong password entirely 123")
    assert a.status_code == b.status_code == 401
    assert a.get_json() == b.get_json()
    assert err(a)["code"] == "invalid_credentials"


@pytest.mark.parametrize("bad", [None, 12, "", "x" * 300])
def test_bad_password_values_are_generic_failures(new_client, bad):
    new_client().register("lee")
    r = new_client().login("lee", bad)
    assert r.status_code == 401 and err(r)["code"] == "invalid_credentials"


def test_malformed_or_unsupported_verifier_fails_closed(app, db, new_client):
    new_client().register("mia")
    for stored in ["", "garbage", "$argon2id$v=19$m=8,t=1,p=1$bad$bad", "$2b$12$abcdefghijklmnopqrstuuABCDEFGHIJKLMNOPQRSTUVWXYZ012", "plaintext password here"]:
        db.execute("UPDATE users SET password_hash = ? WHERE username_key = 'mia'", (stored,))
        r = new_client().login("mia", GOOD_PASSWORD)
        assert r.status_code == 401, stored


def test_non_argon2id_verifier_is_refused_even_if_valid():
    from argon2 import PasswordHasher as A
    hasher = PasswordHasher(time_cost=1, memory_kib=8, parallelism=1)
    argon2i = A(type=__import__("argon2").Type.I, time_cost=1, memory_cost=8, parallelism=1).hash("some password 1234567")
    assert hasher.verify(argon2i, "some password 1234567") is False


def test_stored_verifier_is_argon2id_with_parameters(db, new_client):
    new_client().register("nina")
    h = db.fetchone("SELECT password_hash FROM users WHERE username_key='nina'")[0]
    assert h.startswith("$argon2id$v=19$m=8,t=1,p=1$")
    assert GOOD_PASSWORD not in h


def test_hash_is_upgraded_after_successful_login(app, db, clock):
    weak = Client(app)
    weak.register("olga")
    old = db.fetchone("SELECT password_hash FROM users WHERE username_key='olga'")[0]
    stronger = create_studio_app(db, build_config(argon2_time_cost=2, argon2_memory_kib=16), clock=clock)
    c = Client(stronger)
    assert c.login("olga").status_code == 200
    new = db.fetchone("SELECT password_hash FROM users WHERE username_key='olga'")[0]
    assert new != old and "m=16,t=2,p=1" in new
    assert Client(stronger).login("olga").status_code == 200


# ---- sessions and cookies --------------------------------------------------

def test_login_sets_httponly_samesite_cookie_without_domain(new_client):
    c = new_client()
    c.register("pat")
    r = c.login("pat")
    cookie = next(h for h in r.headers.getlist("Set-Cookie") if h.startswith(SESSION_COOKIE + "="))
    low = cookie.lower()
    assert "httponly" in low and "samesite=lax" in low and "path=/" in low
    assert "domain" not in low
    assert "csrf_token" not in cookie


def test_secure_origin_uses_host_prefix_and_secure_flag(db, clock):
    https = create_studio_app(db, build_config(origins=("https://studio.example.org",)), clock=clock)
    c = Client(https)
    c.raw.environ_base["wsgi.url_scheme"] = "https"
    origin = "https://studio.example.org"
    r = c.raw.get(f"{API}/auth/csrf", headers={"Origin": origin}, base_url=origin)
    token = r.get_json()["csrf_token"]
    csrf_cookie = r.headers["Set-Cookie"]
    assert csrf_cookie.startswith("__Host-csrf=") and "Secure" in csrf_cookie
    h = {"Origin": origin, "X-CSRF-Token": token}
    c.raw.post(f"{API}/auth/register", json={"username": "quinn", "password": GOOD_PASSWORD}, headers=h, base_url=origin)
    r = c.raw.post(f"{API}/auth/login", json={"username": "quinn", "password": GOOD_PASSWORD}, headers=h, base_url=origin)
    cookie = next(x for x in r.headers.getlist("Set-Cookie") if x.startswith("__Host-session="))
    assert "Secure" in cookie and "HttpOnly" in cookie and "Domain" not in cookie


def test_non_loopback_http_origin_is_a_config_error():
    from auth.config import ConfigError
    with pytest.raises(ConfigError):
        build_config(origins=("http://studio.example.org",))


def test_only_a_hash_of_the_session_id_is_stored(client, db):
    raw = client.cookie(SESSION_COOKIE)
    assert raw and len(raw) >= 43  # 256 bits
    rows = db.fetchall("SELECT id_hash FROM sessions")
    assert rows and all(raw != r[0] and raw not in r[0] for r in rows)
    assert not any(raw in str(tuple(r)) for r in db.fetchall("SELECT * FROM sessions"))


def test_login_rotates_session_and_revokes_the_old_one(client, db):
    first = client.cookie(SESSION_COOKIE)
    old_clone = client.clone()
    r = client.login("alice")  # while already holding a session cookie
    assert r.status_code == 200
    second = client.cookie(SESSION_COOKIE)
    assert second != first
    assert old_clone.get(f"{API}/auth/me").status_code == 401  # old ID is dead
    assert client.get(f"{API}/auth/me").status_code == 200


def test_unknown_or_forged_session_cookie_is_401_json(new_client):
    c = new_client()
    c.raw.set_cookie(SESSION_COOKIE, "A" * 43)
    r = c.get(f"{API}/auth/me")
    assert r.status_code == 401 and r.mimetype == "application/json"
    assert err(r)["code"] == "authentication_required"


@pytest.mark.parametrize("junk", ["", "x", "A" * 5000, "%00", "a b"])
def test_malformed_cookie_values_are_401(new_client, junk):
    c = new_client()
    c.raw.set_cookie(SESSION_COOKIE, junk)
    assert c.get(f"{API}/programs").status_code == 401


def test_idle_timeout_expires_session(client, clock):
    clock.advance(29 * 60)
    assert client.get(f"{API}/auth/me").status_code == 200  # activity renews idle
    clock.advance(31 * 60)
    assert client.get(f"{API}/auth/me").status_code == 401


def test_absolute_timeout_expires_even_an_active_session(client, clock):
    for _ in range(24):  # 12 h of activity every 29 minutes
        clock.advance(29 * 60)
        if client.get(f"{API}/auth/me").status_code == 401:
            break
    assert clock.now - 1_700_000_000 >= 12 * 3600 - 29 * 60
    clock.advance(60 * 60)
    assert client.get(f"{API}/auth/me").status_code == 401


def test_logout_revokes_server_side(client):
    stolen = client.clone()
    r = client.post(f"{API}/auth/logout")
    assert r.status_code == 204
    assert "session=;" in "".join(r.headers.getlist("Set-Cookie")) or "Max-Age=0" in "".join(r.headers.getlist("Set-Cookie"))
    assert stolen.get(f"{API}/auth/me").status_code == 401  # replaying the old cookie fails


def test_sessions_survive_a_restart_because_they_are_durable(tmp_path, clock):
    from studio_db.db import Database
    path = tmp_path / "restart.sqlite3"
    db1 = Database(path)
    c = Client(create_studio_app(db1, build_config(), clock=clock))
    c.sign_up_and_in("rosa")
    db1.close()
    db2 = Database(path)
    c2 = Client(create_studio_app(db2, build_config(), clock=clock))  # new process, new secret optional
    for cookie in c.raw._cookies.values():
        c2.raw.set_cookie(cookie.key, cookie.value)
    assert c2.get(f"{API}/auth/me").get_json()["user"]["username"] == "rosa"
    assert c2.login("rosa").status_code == 200  # accounts survive too
    db2.close()


def test_disabled_account_sessions_and_login_rejected(client, db):
    db.execute("UPDATE users SET disabled = 1 WHERE username_key = 'alice'")
    assert client.get(f"{API}/auth/me").status_code == 401
    r = client.login("alice")
    assert r.status_code == 401 and err(r)["code"] == "invalid_credentials"


# ---- password change -----------------------------------------------------

NEW_PW = "a brand new long passphrase 2026"


def test_password_change_rotates_session_and_revokes_others(client, new_client):
    other = new_client()
    other.login("alice")
    before = client.cookie(SESSION_COOKIE)
    old_token = client.token
    r = client.put(f"{API}/auth/password", json={"current_password": GOOD_PASSWORD, "new_password": NEW_PW})
    assert r.status_code == 200
    client.token = r.get_json()["csrf_token"]
    assert client.cookie(SESSION_COOKIE) != before
    assert other.get(f"{API}/auth/me").status_code == 401  # other sessions revoked
    assert client.get(f"{API}/auth/me").status_code == 200  # current rotated + retained
    # tokens from the previous session context are rejected
    r = client.post(f"{API}/programs", json={"name": "x", "source": "1"}, headers={"X-CSRF-Token": old_token})
    assert r.status_code == 403 and err(r)["code"] == "csrf_failed"
    assert new_client().login("alice", GOOD_PASSWORD).status_code == 401
    assert new_client().login("alice", NEW_PW).status_code == 200


def test_password_change_requires_correct_current_password(client):
    r = client.put(f"{API}/auth/password", json={"current_password": "not my password at all", "new_password": NEW_PW})
    assert r.status_code == 400 and err(r)["code"] == "incorrect_password"
    assert client.get(f"{API}/auth/me").status_code == 200  # not mistaken for a dead session


def test_password_change_applies_the_policy_and_must_differ(client):
    for new, field in [("short", "new_password"), (GOOD_PASSWORD, "new_password"), ("password" * 3, "new_password")]:
        r = client.put(f"{API}/auth/password", json={"current_password": GOOD_PASSWORD, "new_password": new})
        assert r.status_code == 400, new


# ---- CSRF and Origin ------------------------------------------------------

def test_register_and_login_require_origin_and_csrf(new_client):
    c = new_client()
    c.bootstrap()
    body = {"username": "sam", "password": GOOD_PASSWORD}
    assert c.post(f"{API}/auth/register", json=body, csrf=False).status_code == 403
    assert c.post(f"{API}/auth/register", json=body, headers={"X-CSRF-Token": "1.bogus"}).status_code == 403
    assert c.post(f"{API}/auth/register", json=body, origin="http://evil.example").status_code == 403
    assert c.post(f"{API}/auth/register", json=body, origin=None).status_code == 403
    assert c.post(f"{API}/auth/register", json=body, origin="null", headers={"Origin": "null"}).status_code == 403
    assert c.post(f"{API}/auth/login", json=body, csrf=False).status_code == 403
    assert c.post(f"{API}/auth/register", json=body).status_code == 202


def test_anonymous_token_needs_its_cookie_context(new_client):
    a, b = new_client(), new_client()
    token = a.bootstrap()
    b.bootstrap()  # b has its own cookie nonce
    r = b.post(f"{API}/auth/register", json={"username": "tim", "password": GOOD_PASSWORD}, headers={"X-CSRF-Token": token})
    assert r.status_code == 403


def test_anonymous_token_expires(new_client, clock):
    c = new_client()
    c.bootstrap()
    clock.advance(3601)
    r = c.post(f"{API}/auth/register", json={"username": "uma", "password": GOOD_PASSWORD})
    assert r.status_code == 403


@pytest.mark.parametrize("method,path", [
    ("post", "/programs"), ("put", "/programs/x"), ("delete", "/programs/x"),
    ("post", "/collections"), ("put", "/collections/x"), ("delete", "/collections/x"),
    ("post", "/collections/x/cases"), ("put", "/collections/x/cases/y"), ("delete", "/collections/x/cases/y"),
    ("post", "/auth/logout"), ("put", "/auth/password"),
])
def test_every_state_change_needs_csrf_and_origin(client, method, path):
    call = getattr(client, method)
    kw = {"json": {}} if method != "delete" else {}
    assert call(f"{API}{path}", csrf=False, **kw).status_code == 403
    assert call(f"{API}{path}", headers={"X-CSRF-Token": "nope"}, **kw).status_code == 403
    assert call(f"{API}{path}", origin="http://evil.example", **kw).status_code == 403
    assert call(f"{API}{path}", origin=None, **kw).status_code == 403
    assert client.get(f"{API}/auth/me").status_code == 200  # the failed attempts did not log out


def test_csrf_failure_does_not_mutate(client):
    client.post(f"{API}/programs", json={"name": "x", "source": "1"}, csrf=False)
    assert client.get(f"{API}/programs").get_json()["items"] == []


def test_missing_session_beats_csrf_check_with_401(new_client):
    r = new_client().post(f"{API}/programs", json={"name": "x", "source": "1"}, csrf=False)
    assert r.status_code == 401


def test_csrf_endpoint_for_signed_in_user_returns_session_token(client):
    r = client.get(f"{API}/auth/csrf")
    assert r.get_json() == {"csrf_token": client.token, "authenticated": True}


# ---- every route is protected -------------------------------------------

def test_every_registered_api_route_is_protected_or_explicitly_public(app, new_client):
    from auth.http import PUBLIC_ROUTES
    c = new_client()
    seen = 0
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith(API):
            continue
        path = rule.rule.replace("<program_id>", "x").replace("<collection_id>", "x").replace("<case_id>", "y")
        for m in rule.methods - {"OPTIONS", "HEAD"}:
            if (m, path) in PUBLIC_ROUTES:
                continue
            seen += 1
            r = c.open(m, path, json={}, csrf=False)
            assert r.status_code == 401 and err(r)["code"] == "authentication_required", (m, path)
    assert seen >= 14


def test_unknown_api_paths_are_401_not_redirects(new_client):
    r = new_client().get(f"{API}/nonexistent")
    assert r.status_code == 401 and r.mimetype == "application/json"


# ---- throttling ---------------------------------------------------------

def make_throttled(db, clock, **kw):
    return Client(create_studio_app(db, build_config(**kw), clock=clock))


def test_login_failures_are_throttled_then_recover(db, clock):
    c = make_throttled(db, clock, login_user_threshold=3, throttle_base_lock=30)
    c.register("vera")
    for _ in range(3):
        assert c.login("vera", "wrong password entirely 123").status_code == 401
    r = c.login("vera", GOOD_PASSWORD)  # even the right password is refused while locked
    assert r.status_code == 429 and err(r)["code"] == "rate_limited"
    assert 1 <= int(r.headers["Retry-After"]) <= 30
    clock.advance(31)
    assert c.login("vera", GOOD_PASSWORD).status_code == 200


def test_requests_during_a_lock_do_not_extend_it(db, clock):
    c = make_throttled(db, clock, login_user_threshold=3, throttle_base_lock=30)
    c.register("walt")
    for _ in range(3):
        c.login("walt", "wrong password entirely 123")
    for _ in range(50):  # hammering a locked account changes nothing
        assert c.login("walt", "wrong password entirely 123").status_code == 429
    clock.advance(31)
    assert c.login("walt", GOOD_PASSWORD).status_code == 200


def test_lock_is_bounded_even_after_many_failures(db, clock):
    c = make_throttled(db, clock, login_user_threshold=2, throttle_base_lock=30, throttle_max_lock=900, throttle_window=10**9)
    c.register("xena")
    for _ in range(40):
        c.login("xena", "wrong password entirely 123")
        clock.advance(901)  # the attacker must wait out each lock to keep failing
    clock.advance(901)
    assert c.login("xena", GOOD_PASSWORD).status_code == 200


def test_unknown_usernames_throttle_the_same_way(db, clock):
    c = make_throttled(db, clock, login_user_threshold=3)
    codes = [c.login("ghost", "wrong password entirely 123").status_code for _ in range(5)]
    assert codes == [401, 401, 401, 429, 429]


def test_address_key_throttles_spraying_across_usernames(db, clock):
    c = make_throttled(db, clock, login_ip_threshold=4, login_user_threshold=100)
    codes = [c.login(f"user{i}", "wrong password entirely 123").status_code for i in range(6)]
    assert codes[:4] == [401] * 4 and codes[4:] == [429, 429]


def test_registration_is_rate_limited(db, clock):
    c = make_throttled(db, clock, register_per_hour=3)
    codes = [c.register(f"newuser{i}").status_code for i in range(5)]
    assert codes == [202, 202, 202, 429, 429]
    clock.advance(3601)
    assert c.register("newuser9").status_code == 202


def test_password_change_failures_are_throttled(db, clock):
    c = make_throttled(db, clock, password_threshold=3)
    c.sign_up_and_in("yuri")
    bad = {"current_password": "not my password at all", "new_password": NEW_PW}
    codes = [c.put(f"{API}/auth/password", json=bad).status_code for _ in range(5)]
    assert codes == [400, 400, 400, 429, 429]


# ---- no secrets in responses or logs ------------------------------------

def test_no_secrets_in_any_auth_response_or_log(client, new_client, db, caplog):
    caplog.set_level(logging.DEBUG)
    secrets_ = [GOOD_PASSWORD, client.cookie(SESSION_COOKIE), client.token]
    verifier = db.fetchone("SELECT password_hash FROM users")[0]
    bodies = []
    for r in [
        client.get(f"{API}/auth/me"),
        client.get(f"{API}/auth/csrf"),
        client.get(f"{API}/programs"),
        client.post(f"{API}/programs", json={"name": "a"}),
        new_client().login("alice", "wrong password entirely 123"),
        client.put(f"{API}/auth/password", json={"current_password": "wrong wrong wrong wrong", "new_password": NEW_PW}),
    ]:
        bodies.append(r.get_data(as_text=True))
    me = client.get(f"{API}/auth/me").get_data(as_text=True)
    assert "$argon2" not in me and verifier not in "".join(bodies)
    for s in secrets_[:2]:
        assert s not in "".join(bodies)
    logs = caplog.text
    for s in secrets_ + [verifier, "wrong password entirely 123"]:
        assert s not in logs
