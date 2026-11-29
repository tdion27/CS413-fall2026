"""Host composition: /rpc and the studio page are mounted next to the API, and
the database package itself never touches LAMBDA3."""

import subprocess
import sys
from pathlib import Path

import pytest

from studio_host import create_studio_app

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def host():
    return create_studio_app().test_client()


def test_index_page_is_served(host):
    r = host.get("/")
    assert r.status_code == 200 and r.mimetype == "text/html"
    assert b"LAMBDA-studio" in r.data and b"/static/js/main.js" in r.data


@pytest.mark.parametrize("name", ["main", "storage-adapter", "rpc-client", "runner", "studio", "ui"])
def test_client_modules_are_served(host, name):
    r = host.get(f"/static/js/{name}.js")
    assert r.status_code == 200 and "javascript" in r.mimetype


def test_static_path_traversal_is_refused(host):
    assert host.get("/static/../app.py").status_code == 404
    assert host.get("/static/%2e%2e/app.py").status_code == 404


def test_api_and_host_share_one_app(host):
    assert host.get("/api/v1/health").get_json() == {"status": "ok", "version": "1.0"}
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
        "import sys, studio_db.routes, studio_db.service, studio_db.memory_store\n"
        "from studio_db.routes import create_app\n"
        "c = create_app().test_client()\n"
        "c.post('/api/v1/programs', json={'name': 'a', 'source': 'if then'})\n"
        "bad = [m for m in sys.modules if m in ('lambda3', 'basics0', 'lambda_service', 'jsonrpc')]\n"
        "assert not bad, bad\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); {code}"],
                          capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stderr
