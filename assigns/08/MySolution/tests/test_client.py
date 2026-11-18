"""Run the browser client's Node tests against a live instance of the service.

The Node tests under client_tests/ cover the transport, board logic, playback
state machine, and DOM controls (jsdom). This wrapper starts the real Flask app
on a free port so integration.test.mjs can drive the client against the real
LAMBDA3-backed service, and fails if any Node test fails.
"""

import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from werkzeug.serving import make_server

from app import STATIC_DIR, create_app

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


@pytest.fixture
def live_url():
    server = make_server("127.0.0.1", 0, create_app(), threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    thread.join()


def test_node_client_suite_passes_against_the_live_service(live_url):
    result = subprocess.run(
        [NODE, "--test", "client_tests/"],
        cwd=ROOT,
        env={**os.environ, "QUEENS_URL": live_url},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]
    assert "fail 0" in result.stdout


def test_index_html_and_assets_are_served():
    client = create_app().test_client()
    page = client.get("/")
    assert page.status_code == 200 and page.mimetype == "text/html"
    html = page.get_data(as_text=True)
    assert '<script type="module" src="/static/js/main.js">' in html
    for name in ("main.js", "app.js", "player.js", "board.js", "rpc-client.js"):
        response = client.get(f"/static/js/{name}")
        assert response.status_code == 200, name
        assert "javascript" in response.mimetype
    assert client.get("/static/style.css").status_code == 200


def test_client_has_no_external_dependencies():
    for path in list(STATIC_DIR.rglob("*.js")) + [STATIC_DIR / "index.html", STATIC_DIR / "style.css"]:
        text = path.read_text()
        assert "http://" not in text and "https://" not in text, path.name
        assert "cdn." not in text, path.name
