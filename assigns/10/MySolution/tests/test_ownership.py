"""Per-account isolation and the durable store's transaction behavior."""

import json

import pytest

from conftest import API, Client, build_config
from helpers import add_case, case_body, error_of, etag, make_collection, make_program
from studio_db.db import Database
from studio_db.errors import MAX_PROGRAMS
from studio_host import create_studio_app


@pytest.fixture
def bob(new_client):
    c = new_client()
    c.sign_up_and_in("bob")
    return c


def test_other_users_records_are_404_exactly_like_unknown_ids(client, bob):
    p = make_program(client, "mine")
    c = make_collection(client, "mine")
    c = add_case(client, c)
    case_id = c["cases"][0]["id"]
    ghost = "doesnotexist"

    def probe(who, pid, cid, case):
        r = []
        r.append(who.get(f"{API}/programs/{pid}"))
        r.append(who.put(f"{API}/programs/{pid}", json={"name": "z", "source": "1"}, headers={"If-Match": etag(1)}))
        r.append(who.delete(f"{API}/programs/{pid}", headers={"If-Match": etag(1)}))
        r.append(who.get(f"{API}/collections/{cid}"))
        r.append(who.put(f"{API}/collections/{cid}", json={"name": "z"}, headers={"If-Match": etag(2)}))
        r.append(who.delete(f"{API}/collections/{cid}", headers={"If-Match": etag(2)}))
        r.append(who.post(f"{API}/collections/{cid}/cases", json=case_body("n"), headers={"If-Match": etag(2)}))
        r.append(who.put(f"{API}/collections/{cid}/cases/{case}", json=case_body("n"), headers={"If-Match": etag(2)}))
        r.append(who.delete(f"{API}/collections/{cid}/cases/{case}", headers={"If-Match": etag(2)}))
        return r

    foreign = probe(bob, p["id"], c["id"], case_id)
    unknown = probe(bob, ghost, ghost, ghost)
    assert [r.status_code for r in foreign] == [404] * 9
    for a, b in zip(foreign, unknown):
        assert a.get_json() == b.get_json() or a.get_json()["error"]["code"] == b.get_json()["error"]["code"] == "record_not_found"
    # ...and nothing of alice's changed
    assert client.get(f"{API}/programs/{p['id']}").get_json()["program"]["revision"] == 1
    assert client.get(f"{API}/collections/{c['id']}").get_json()["collection"]["revision"] == 2


def test_lists_show_only_own_records(client, bob):
    make_program(client, "a1")
    make_collection(client, "a1")
    assert bob.get(f"{API}/programs").get_json()["items"] == []
    assert bob.get(f"{API}/collections").get_json()["items"] == []
    make_program(bob, "b1")
    assert [p["name"] for p in client.get(f"{API}/programs").get_json()["items"]] == ["a1"]


def test_names_are_unique_per_account_not_globally(client, bob):
    make_program(client, "shared-name")
    make_program(bob, "shared-name")  # no 409, and no hint alice has it
    r = client.post(f"{API}/programs", json={"name": "shared-name", "source": "1"})
    assert r.status_code == 409
    make_collection(client, "c")
    make_collection(bob, "c")


def test_capacity_is_per_account(client, bob, db):
    # fill alice's quota directly (fast), then confirm bob is unaffected
    uid = db.fetchone("SELECT id FROM users WHERE username_key = 'alice'")[0]
    with db.transaction() as conn:
        conn.executemany(
            "INSERT INTO programs (id, owner_id, name, source, description, created_at, updated_at, revision)"
            " VALUES (?,?,?,?,?,?,?,1)",
            [(f"id{i}", uid, f"n{i}", "1", "", "t", "t") for i in range(MAX_PROGRAMS)],
        )
    r = client.post(f"{API}/programs", json={"name": "overflow", "source": "1"})
    assert r.status_code == 409 and error_of(r)["code"] == "capacity_limit"
    assert bob.post(f"{API}/programs", json={"name": "fine", "source": "1"}).status_code == 201


def test_cursors_are_bound_to_their_account(client, bob):
    for i in range(3):
        make_program(client, f"p{i}")
        make_program(bob, f"q{i}")
    cursor = client.get(f"{API}/programs?limit=1").get_json()["next_cursor"]
    r = bob.get(f"{API}/programs?limit=1&cursor={cursor}")
    assert r.status_code == 400  # same response as an unknown cursor
    assert client.get(f"{API}/programs?limit=1&cursor={cursor}").status_code == 200
    # a cursor minted for bob works for bob only, and shows only bob's data
    bc = bob.get(f"{API}/programs?limit=1").get_json()
    rest = bob.get(f"{API}/programs?limit=5&cursor={bc['next_cursor']}").get_json()
    assert all(p["name"].startswith("q") for p in rest["items"])
    assert client.get(f"{API}/programs?limit=1&cursor={bc['next_cursor']}").status_code == 400


def test_body_cannot_set_owner(client, bob):
    r = client.post(f"{API}/programs", json={"name": "x", "source": "1", "owner_id": "u_other"})
    assert r.status_code == 400
    r = client.post(f"{API}/programs?owner_id=whoever", json={"name": "y", "source": "1"})
    assert r.status_code == 201  # query ignored: owner comes from the session only
    assert "y" in [p["name"] for p in client.get(f"{API}/programs").get_json()["items"]]
    assert bob.get(f"{API}/programs").get_json()["items"] == []


def test_ownership_survives_username_manipulation(client, db):
    make_program(client, "mine")
    # Another account whose *username* equals alice's user ID cannot see her data.
    uid = db.fetchone("SELECT id FROM users WHERE username_key='alice'")[0]
    c = Client(client.app)
    c.sign_up_and_in(uid.replace("_", "-")[:32] if len(uid) >= 3 else "x" * 3)
    assert c.get(f"{API}/programs").get_json()["items"] == []


def test_foreign_keys_enforced_and_data_scoped_in_schema(db):
    assert db.fetchone("PRAGMA foreign_keys")[0] == 1
    with pytest.raises(Exception):
        db.execute("INSERT INTO programs (id, owner_id, name, source, description, created_at, updated_at, revision)"
                   " VALUES ('x','nobody','n','s','','t','t',1)")


# ---- durability --------------------------------------------------------

def test_data_survives_restart(tmp_path, clock):
    path = tmp_path / "d.sqlite3"
    db1 = Database(path)
    c = Client(create_studio_app(db1, build_config(), clock=clock))
    c.sign_up_and_in("carla")
    p = make_program(c, "kept", source="1 + 2")
    col = add_case(c, make_collection(c, "col"), name="t1")
    db1.close()
    db2 = Database(path)
    c2 = Client(create_studio_app(db2, build_config(), clock=clock))
    assert c2.login("carla").status_code == 200
    assert c2.get(f"{API}/programs/{p['id']}").get_json()["program"] == p
    assert c2.get(f"{API}/collections/{col['id']}").get_json()["collection"] == col
    assert db2.integrity_errors() == []
    db2.close()


def test_failed_commit_leaves_the_prior_state_and_is_not_reported_as_saved(tmp_path, clock):
    path = tmp_path / "f.sqlite3"
    db = Database(path)
    c = Client(create_studio_app(db, build_config(), clock=clock))
    c.sign_up_and_in("dana")
    col = add_case(c, make_collection(c, "col"), name="t1")

    def explode():
        raise OSError("disk full (injected)")

    db.before_commit = explode
    r = c.post(f"{API}/collections/{col['id']}/cases", json=case_body("t2"), headers={"If-Match": etag(col["revision"])})
    assert r.status_code == 500 and "disk full" not in r.get_data(as_text=True)
    db.before_commit = None
    after = c.get(f"{API}/collections/{col['id']}").get_json()["collection"]
    assert after == col  # no partial case, revision unchanged
    r = c.post(f"{API}/collections/{col['id']}/cases", json=case_body("t2"), headers={"If-Match": etag(col["revision"])})
    assert r.status_code == 201  # and a retry works
    assert db.integrity_errors() == []
    db.close()


def test_case_mutation_is_all_or_nothing_inside_the_store(client, db):
    col = add_case(client, make_collection(client, "col"), name="t1")
    from studio_db.sqlite_store import SqliteStore
    store = SqliteStore(db)
    uid = db.fetchone("SELECT id FROM users WHERE username_key='alice'")[0]
    broken = {**col, "revision": 9, "cases": [col["cases"][0], {**col["cases"][0]}]}  # duplicate case id
    with pytest.raises(Exception):
        store.replace(uid, "collection", broken)
    assert store.get(uid, "collection", col["id"]) == col


def test_cases_keep_their_order_and_expected_json_roundtrips(client):
    col = make_collection(client, "ordered")
    for name in ["c", "a", "b"]:
        col = add_case(client, col, name=name, expected={"kind": "error", "category": "type"})
    got = client.get(f"{API}/collections/{col['id']}").get_json()["collection"]
    assert [c["name"] for c in got["cases"]] == ["c", "a", "b"]
    assert got["cases"][0]["expected"] == {"kind": "error", "category": "type"}


def test_integrity_check_and_wal_settings(db):
    assert db.integrity_errors() == []
    assert db.fetchone("PRAGMA journal_mode")[0] == "wal"
    assert db.fetchone("PRAGMA synchronous")[0] == 2  # FULL
    assert db.fetchone("PRAGMA user_version")[0] >= 1


def test_database_refuses_a_newer_schema(tmp_path):
    from studio_db.db import SchemaError
    path = tmp_path / "n.sqlite3"
    Database(path).close()
    import sqlite3
    con = sqlite3.connect(path)
    con.execute("PRAGMA user_version = 99")
    con.close()
    with pytest.raises(SchemaError):
        Database(path)
