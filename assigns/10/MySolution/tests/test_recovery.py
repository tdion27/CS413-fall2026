"""Crash recovery, backup, restore and integrity tooling (real files, real
subprocesses; nothing mocked)."""

import os
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import dbtool
from conftest import API, GOOD_PASSWORD, Client, build_config
from helpers import add_case, case_body, etag, make_collection, make_program
from studio_db.db import Database
from studio_host import create_studio_app

ROOT = Path(__file__).resolve().parent.parent


def seeded(path, clock):
    db = Database(path)
    c = Client(create_studio_app(db, build_config(), clock=clock))
    c.sign_up_and_in("zoe")
    make_program(c, "prog", source="1 + 2")
    col = add_case(c, make_collection(c, "col"), name="t1")
    uid = db.fetchone("SELECT id FROM users")[0]
    return db, c, uid, col


@pytest.mark.parametrize("when", ["before", "after"])
def test_process_killed_around_commit_is_consistent(tmp_path, clock, when):
    path = tmp_path / "crash.sqlite3"
    db, c, uid, col = seeded(path, clock)
    db.close()
    done = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "crash_child.py"), str(path), uid, col["id"], str(col["revision"]), when],
        capture_output=True, text=True,
    )
    assert done.returncode == 9, done.stderr  # killed, not a clean exit
    db2 = Database(path)
    assert db2.integrity_errors() == []
    got = Client(create_studio_app(db2, build_config(), clock=clock))
    assert got.login("zoe").status_code == 200
    stored = got.get(f"{API}/collections/{col['id']}").get_json()["collection"]
    if when == "before":  # uncommitted: the complete prior state
        assert stored == col
    else:  # committed: the complete new state, revision and case together
        assert stored["revision"] == col["revision"] + 1
        assert [x["name"] for x in stored["cases"]] == ["t1", "crashy"]
    db2.close()


def test_backup_is_outside_live_db_private_and_secret_free(tmp_path, clock):
    live = tmp_path / "live.sqlite3"
    db, c, uid, _ = seeded(live, clock)
    raw_session = c.cookie("session")
    out = dbtool.backup(live, tmp_path / "bk" / "b.sqlite3")  # service still has the DB open
    assert out.parent != live.parent
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert stat.S_IMODE(out.parent.stat().st_mode) == 0o700
    data = out.read_bytes()
    assert raw_session.encode() not in data
    assert GOOD_PASSWORD.encode() not in data
    con = sqlite3.connect(out)
    assert con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM throttle").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM programs").fetchone()[0] == 1
    assert con.execute("SELECT journal_mode FROM pragma_journal_mode").fetchone()[0] == "delete"
    con.close()
    assert not Path(str(out) + "-wal").exists()
    db.close()


def test_backup_refuses_the_live_file_or_overwrite(tmp_path, clock):
    live = tmp_path / "live.sqlite3"
    db, *_ = seeded(live, clock)
    with pytest.raises(dbtool.ToolError):
        dbtool.backup(live, live)
    with pytest.raises(dbtool.ToolError):
        dbtool.backup(live, Path(str(live) + "-wal"))
    first = dbtool.backup(live, tmp_path / "b" / "x.sqlite3")
    with pytest.raises(dbtool.ToolError):
        dbtool.backup(live, first)
    db.close()


def test_restore_brings_back_data_and_revokes_sessions(tmp_path, clock):
    live = tmp_path / "live.sqlite3"
    db, c, uid, col = seeded(live, clock)
    backup = dbtool.backup(live, tmp_path / "b" / "x.sqlite3")
    make_program(c, "after-backup")  # change made after the backup
    db.close()
    safety = dbtool.restore(backup, live)
    assert safety and safety.exists()  # old data kept for rollback
    db2 = Database(live)
    assert db2.integrity_errors() == []
    c2 = Client(create_studio_app(db2, build_config(), clock=clock))
    for cookie in c.raw._cookies.values():  # the pre-restore browser session
        c2.raw.set_cookie(cookie.key, cookie.value)
    assert c2.get(f"{API}/auth/me").status_code == 401  # not revived
    assert c2.login("zoe").status_code == 200
    names = [p["name"] for p in c2.get(f"{API}/programs").get_json()["items"]]
    assert names == ["prog"]  # state as of the backup
    assert c2.get(f"{API}/collections/{col['id']}").get_json()["collection"] == col
    db2.close()


def test_restore_is_validated_before_touching_live_data(tmp_path, clock):
    live = tmp_path / "live.sqlite3"
    db, *_ = seeded(live, clock)
    db.close()
    before = live.read_bytes() if live.exists() else b""
    cases = {
        "garbage": b"this is not a database at all" * 50,
        "empty": b"",
    }
    for name, content in cases.items():
        bad = tmp_path / f"{name}.sqlite3"
        bad.write_bytes(content)
        with pytest.raises(dbtool.ToolError):
            dbtool.restore(bad, live)
    wrong = tmp_path / "other.sqlite3"
    con = sqlite3.connect(wrong)
    con.execute("CREATE TABLE t(x)")
    con.commit()
    con.close()
    with pytest.raises(dbtool.ToolError):
        dbtool.restore(wrong, live)
    corrupt = dbtool.backup(live, tmp_path / "b" / "ok.sqlite3")
    raw = bytearray(corrupt.read_bytes())
    raw[len(raw) // 2 : len(raw) // 2 + 600] = os.urandom(600)  # damage the middle
    corrupt.chmod(0o600)
    corrupt.write_bytes(bytes(raw))
    with pytest.raises(dbtool.ToolError):
        dbtool.restore(corrupt, live)
    db2 = Database(live)  # live database is still healthy and populated
    assert db2.integrity_errors() == []
    assert db2.fetchone("SELECT COUNT(*) FROM programs")[0] == 1
    db2.close()


def test_restore_refuses_while_a_write_is_in_flight(tmp_path, clock):
    live = tmp_path / "live.sqlite3"
    db, *_ = seeded(live, clock)
    backup = dbtool.backup(live, tmp_path / "b" / "x.sqlite3")
    with db.transaction():  # a write transaction is in flight
        with pytest.raises(dbtool.ToolError):
            dbtool.restore(backup, live)
    db.close()


def test_restore_cannot_detect_an_idle_open_service(tmp_path, clock):
    """Documents a known limit: the guard (BEGIN EXCLUSIVE) only notices an
    ACTIVE writer. A service that is running but idle holds no lock, so restore
    goes ahead. Operators must stop the service first (README, dbtool docs)."""
    live = tmp_path / "live.sqlite3"
    db, *_ = seeded(live, clock)  # connection open, no transaction in flight
    backup = dbtool.backup(live, tmp_path / "b" / "x.sqlite3")
    dbtool.restore(backup, live)  # does NOT raise
    db.close()


def test_command_line_roundtrip(tmp_path, clock):
    live = tmp_path / "cli.sqlite3"
    db, *_ = seeded(live, clock)
    db.close()
    run = lambda *a: subprocess.run([sys.executable, str(ROOT / "dbtool.py"), "--db", str(live), *a], capture_output=True, text=True, cwd=ROOT)  # noqa: E731
    assert run("check").returncode == 0
    bk = tmp_path / "out" / "cli-backup.sqlite3"
    assert run("backup", "--out", str(bk)).returncode == 0
    assert run("verify", str(bk)).returncode == 0
    assert run("restore", str(bk)).returncode == 2  # needs --yes
    done = run("restore", str(bk), "--yes")
    assert done.returncode == 0 and "sessions cleared" in done.stdout
    assert run("check").returncode == 0
    live.write_bytes(b"corrupt" * 100)
    assert run("check").returncode == 1
