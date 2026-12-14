"""Run the browser-client test suite (Node) against a real running server.

Starts ``app.py`` on a free port, waits for /api/v1/health, then runs
``node --test client_tests/`` with STUDIO_URL set, so the studio-level
integration tests use the real database service AND the real LAMBDA3 service.
Skipped if Node.js or the installed dev dependency (jsdom) is missing.
"""

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(
    NODE is None or not (ROOT / "node_modules" / "jsdom").exists(),
    reason="needs Node.js and `npm install` (jsdom)",
)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server_url(tmp_path_factory):
    port = _free_port()
    env = {**os.environ,
           "STUDIO_DB_PATH": str(tmp_path_factory.mktemp("srv") / "studio.sqlite3"),  # never the real DB
           "STUDIO_REGISTER_PER_HOUR": "1000"}  # many test accounts from one address
    proc = subprocess.Popen([sys.executable, str(ROOT / "app.py"), "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"{url}/api/v1/health", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("server did not start")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_node_client_suite_against_live_server(server_url):
    env = {**os.environ, "STUDIO_URL": server_url, "NODE_NO_WARNINGS": "1"}
    done = subprocess.run([NODE, "--test", "client_tests/"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=180)
    summary = "\n".join(l for l in done.stdout.splitlines() if l.startswith("ℹ"))
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]
    assert "ℹ skipped 0" in summary, summary
    print(summary)
