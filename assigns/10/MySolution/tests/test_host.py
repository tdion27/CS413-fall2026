"""Host composition: /rpc and the studio page are mounted next to the API, and
the database package itself never touches LAMBDA3."""

import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def host(client):
    return client  # signed-in browser; /rpc and static files are public anyway


def test_index_page_is_served(host):
    r = host.get("/")
    assert r.status_code == 200 and r.mimetype == "text/html"
    assert b"LAMBDA-studio" in r.data and b"/studio/js/main.js" in r.data


@pytest.mark.parametrize("name", ["main", "storage-adapter", "rpc-client", "runner", "studio", "ui"])
def test_client_modules_are_served(host, name):
    r = host.get(f"/studio/js/{name}.js")
    assert r.status_code == 200 and "javascript" in r.mimetype


def test_static_path_traversal_is_refused(host):
    assert host.get("/studio/../app.py").status_code == 404
    assert host.get("/studio/%2e%2e/app.py").status_code == 404


def test_api_and_host_share_one_app(host):
    assert host.get("/api/v1/health").get_json() == {"status": "ok", "version": "2.0"}
    r = host.post("/rpc", json={"jsonrpc": "2.0", "method": "service.health", "params": {}, "id": 1})
    assert r.get_json()["result"]["status"] == "ok"


def test_rpc_interprets_through_lambda3(host):
    def call(source):
        return host.post("/rpc", json={"jsonrpc": "2.0", "method": "lambda.interpret",
                                       "params": {"source": source}, "id": 1}).get_json()
    assert call("6 * 7")["result"] == {"type": "sint", "value": "42"}
    assert call("if then")["error"]["code"] == -32010
    assert call("1 + true")["error"]["code"] == -32011


def test_rpc_rejects_wrong_media_type_and_size(host):
    assert host.post("/rpc", data="x", headers={"Content-Type": "text/plain"}).status_code == 415
    big = '{"jsonrpc":"2.0","method":"service.health","id":1,"x":"' + "a" * (1024 * 1024) + '"}'
    assert host.post("/rpc", data=big, headers={"Content-Type": "application/json"}).status_code == 413


def test_database_never_executes_or_inspects_lambda_source(host):
    """Hostile or broken source is stored verbatim and never run or parsed."""
    nasty = "if then ((( 1 + true __import__('os').system('echo hi') while(true)"
    r = host.post("/api/v1/programs", json={"name": "nasty", "source": nasty})
    assert r.status_code == 201 and r.get_json()["program"]["source"] == nasty
    r = host.post("/api/v1/collections", json={"name": "c"})
    c = r.get_json()["collection"]
    r = host.post(f"/api/v1/collections/{c['id']}/cases", headers={"If-Match": '"1"'},
                  json={"name": "t", "source": nasty, "expected": {"kind": "value", "value": "0"}})
    assert r.status_code == 201


def test_database_package_does_not_import_lambda3():
    code = (
        "import sys, studio_db.routes, studio_db.service, studio_db.sqlite_store, auth.service\n"
        "from studio_db.routes import create_app\n"
        "from studio_db.db import Database\n"
        "from studio_db.sqlite_store import SqliteStore\n"
        "from auth.config import AuthConfig\n"
        "from auth.service import AuthService\n"
        "db = Database(':memory:')\n"
        "cfg = AuthConfig(origins=('http://127.0.0.1:8000',), argon2_memory_kib=8, argon2_time_cost=1)\n"
        "c = create_app(SqliteStore(db), AuthService(db, cfg)).test_client()\n"
        "assert c.post('/api/v1/programs', json={'name': 'a', 'source': 'if then'}).status_code == 401\n"
        "bad = [m for m in sys.modules if m in ('lambda3', 'basics0', 'lambda_service', 'jsonrpc')]\n"
        "assert not bad, bad\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); {code}"],
                          capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stderr


def test_signin_and_register_pages_are_public_with_strict_csp(new_client):
    anon = new_client()
    for path, marker in [("/signin", b'data-page="signin"'), ("/register", b'data-page="register"'), ("/", b"main.js")]:
        r = anon.get(path)
        assert r.status_code == 200 and r.mimetype == "text/html" and marker in r.data, path
        csp = r.headers["Content-Security-Policy"]
        assert "default-src 'none'" in csp and "script-src 'self'" in csp
        assert "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp
        assert r.headers["Cache-Control"] == "no-store"
    assert anon.get("/studio/js/auth-pages.js").status_code == 200


def test_pages_contain_no_inline_script_or_secrets(new_client):
    import re
    anon = new_client()
    for path in ("/", "/signin", "/register"):
        html = anon.get(path).get_data(as_text=True)
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), path
        assert "csrf" not in html.lower() and "session" not in html.lower()


def test_rpc_stays_public_and_cookie_free(new_client):
    r = new_client().post("/rpc", json={"jsonrpc": "2.0", "id": 1, "method": "lambda.interpret", "params": {"source": "1 + 2"}}, csrf=False, origin=None)
    assert r.status_code == 200 and r.get_json()["result"]["value"] == "3"
    assert "Set-Cookie" not in r.headers
