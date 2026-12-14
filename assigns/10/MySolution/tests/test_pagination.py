"""Deterministic ordering, bounded pages, opaque cursors, snapshot semantics."""

import base64

import pytest

from helpers import (
    add_case, delete, error_of, etag, get, make_collection, make_program, put,
)
from studio_db import errors, service as service_module


def names(response):
    return [i["name"] for i in response.get_json()["items"]]


def walk(client, path, limit):
    """Follow a whole cursor chain; return (list of pages)."""
    pages, cursor = [], None
    while True:
        q = f"{path}?limit={limit}" + (f"&cursor={cursor}" if cursor else "")
        body = get(client, q).get_json()
        pages.append(body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


def seed(client, n):
    for i in range(n):
        make_program(client, name=f"p{i:02d}")


def test_empty_list(client):
    assert get(client, "/programs").get_json() == {"items": [], "next_cursor": None}
    assert get(client, "/collections").get_json() == {"items": [], "next_cursor": None}


def test_default_limit_is_50(client):
    seed(client, 55)
    body = get(client, "/programs").get_json()
    assert len(body["items"]) == 50 and body["next_cursor"]


def test_pages_cover_everything_once_in_order(client):
    seed(client, 7)
    pages = walk(client, "/programs", 3)
    assert [len(p) for p in pages] == [3, 3, 1]
    assert [i["name"] for p in pages for i in p] == [f"p{i:02d}" for i in range(7)]


def test_exact_multiple_has_no_trailing_empty_page(client):
    seed(client, 6)
    pages = walk(client, "/programs", 3)
    assert [len(p) for p in pages] == [3, 3]


def test_single_page_has_null_cursor(client):
    seed(client, 3)
    assert get(client, "/programs?limit=3").get_json()["next_cursor"] is None
    assert get(client, "/programs?limit=100").get_json()["next_cursor"] is None


def test_limit_boundaries(client):
    seed(client, 2)
    assert len(get(client, "/programs?limit=1").get_json()["items"]) == 1
    assert get(client, "/programs?limit=100").status_code == 200


@pytest.mark.parametrize(
    "limit", ["0", "101", "-1", "abc", "", "1.5", "+5", " 5", "5 ", "1e1", "٣"]
)
def test_invalid_limit_is_400(client, limit):
    r = get(client, f"/programs?limit={limit}")
    assert r.status_code == 400
    err = error_of(r)
    assert err["code"] == "invalid_request" and err["field"] == "limit"


@pytest.mark.parametrize(
    "cursor", ["", "!!!", "garbage", "bm90LWEtY3Vyc29y", "YS5i", "dG9rZW4uMA"]
)
def test_malformed_or_unknown_cursor_is_400(client, cursor):
    seed(client, 3)
    r = get(client, f"/programs?limit=1&cursor={cursor}")
    assert r.status_code == 400
    err = error_of(r)
    assert err["code"] == "invalid_request" and err["field"] == "cursor"


def test_cursor_with_offset_beyond_snapshot_is_400(client):
    seed(client, 3)
    cur = get(client, "/programs?limit=1").get_json()["next_cursor"]
    token = base64.urlsafe_b64decode(cur + "=" * (-len(cur) % 4)).decode().rsplit(".", 1)[0]
    forged = base64.urlsafe_b64encode(f"{token}.99".encode()).decode().rstrip("=")
    assert get(client, f"/programs?limit=1&cursor={forged}").status_code == 400


def test_cursor_is_not_valid_for_the_other_list(client):
    seed(client, 3)
    for i in range(3):
        make_collection(client, name=f"c{i}")
    cur = get(client, "/programs?limit=1").get_json()["next_cursor"]
    assert get(client, f"/collections?limit=1&cursor={cur}").status_code == 400


def test_limit_may_change_between_pages(client):
    seed(client, 6)
    first = get(client, "/programs?limit=2").get_json()
    second = get(client, f"/programs?limit=3&cursor={first['next_cursor']}").get_json()
    assert [i["name"] for i in second["items"]] == ["p02", "p03", "p04"]
    last = get(client, f"/programs?limit=3&cursor={second['next_cursor']}").get_json()
    assert [i["name"] for i in last["items"]] == ["p05"] and last["next_cursor"] is None


def test_snapshot_excludes_later_additions(client):
    seed(client, 4)
    first = get(client, "/programs?limit=2").get_json()
    make_program(client, name="late")
    rest = get(client, f"/programs?limit=10&cursor={first['next_cursor']}").get_json()
    assert [i["name"] for i in rest["items"]] == ["p02", "p03"]
    assert rest["next_cursor"] is None
    assert "late" in names(get(client, "/programs"))  # a new chain sees it


def test_snapshot_keeps_captured_version_of_updated_records(client):
    seed(client, 4)
    first = get(client, "/programs?limit=2").get_json()
    target = get(client, "/programs?limit=100").get_json()["items"][3]
    put(client, f"/programs/{target['id']}", {"name": "changed", "source": "new"}, 1)
    rest = get(client, f"/programs?limit=10&cursor={first['next_cursor']}").get_json()
    assert rest["items"][1] == target  # old representation, revision 1
    assert rest["items"][1]["revision"] == 1
    assert get(client, f"/programs/{target['id']}").get_json()["program"]["revision"] == 2


def test_snapshot_retains_deleted_records(client):
    seed(client, 4)
    first = get(client, "/programs?limit=2").get_json()
    items = get(client, "/programs?limit=100").get_json()["items"]
    delete(client, f"/programs/{items[2]['id']}", 1)
    delete(client, f"/programs/{items[0]['id']}", 1)
    rest = get(client, f"/programs?limit=10&cursor={first['next_cursor']}").get_json()
    assert [i["name"] for i in rest["items"]] == ["p02", "p03"]
    assert get(client, f"/programs/{items[2]['id']}").status_code == 404


def test_cursor_reusable_and_stable(client):
    seed(client, 5)
    cur = get(client, "/programs?limit=2").get_json()["next_cursor"]
    a = get(client, f"/programs?limit=2&cursor={cur}").get_json()
    make_program(client, name="late")
    b = get(client, f"/programs?limit=2&cursor={cur}").get_json()
    assert a == b


def test_two_chains_are_independent_snapshots(client):
    seed(client, 4)
    one = get(client, "/programs?limit=2").get_json()
    make_program(client, name="late")
    two = get(client, "/programs?limit=2").get_json()
    r1 = get(client, f"/programs?limit=10&cursor={one['next_cursor']}").get_json()
    r2 = get(client, f"/programs?limit=10&cursor={two['next_cursor']}").get_json()
    assert len(r1["items"]) == 2 and len(r2["items"]) == 3


def test_collection_pages_snapshot_cases_too(client):
    cs = [make_collection(client, name=f"c{i}") for i in range(3)]
    first = get(client, "/collections?limit=1").get_json()
    add_case(client, cs[1], name="late-case")
    rest = get(client, f"/collections?limit=5&cursor={first['next_cursor']}").get_json()
    assert [c["name"] for c in rest["items"]] == ["c1", "c2"]
    assert rest["items"][0]["cases"] == [] and rest["items"][0]["revision"] == 1


def _small_snapshot_client(db, config, clock, max_snapshots=2):
    from auth.service import AuthService
    from conftest import Client
    from studio_db.routes import create_app
    from studio_db.sqlite_store import SqliteStore

    app = create_app(SqliteStore(db, max_snapshots=max_snapshots, clock=clock), AuthService(db, config, clock))
    c = Client(app)
    c.sign_up_and_in("bob")
    return c


def test_oldest_snapshot_is_evicted(db, config, clock):
    small = _small_snapshot_client(db, config, clock)
    seed(small, 4)
    cursors = [get(small, "/programs?limit=1").get_json()["next_cursor"] for _ in range(3)]
    assert get(small, f"/programs?limit=1&cursor={cursors[0]}").status_code == 400
    assert get(small, f"/programs?limit=1&cursor={cursors[1]}").status_code == 200
    assert get(small, f"/programs?limit=1&cursor={cursors[2]}").status_code == 200


def test_using_a_cursor_keeps_its_snapshot_alive(db, config, clock):
    small = _small_snapshot_client(db, config, clock)
    seed(small, 4)
    old = get(small, "/programs?limit=1").get_json()["next_cursor"]
    clock.advance(1)
    mid = get(small, "/programs?limit=1").get_json()["next_cursor"]
    clock.advance(1)
    assert get(small, f"/programs?limit=1&cursor={old}").status_code == 200  # touch
    clock.advance(1)
    get(small, "/programs?limit=1")  # evicts mid, not old
    assert get(small, f"/programs?limit=1&cursor={old}").status_code == 200
    assert get(small, f"/programs?limit=1&cursor={mid}").status_code == 400


def test_snapshots_expire_after_their_lifetime(client, clock):
    seed(client, 3)
    cur = get(client, "/programs?limit=1").get_json()["next_cursor"]
    clock.advance(14 * 60)
    assert get(client, f"/programs?limit=1&cursor={cur}").status_code == 200
    clock.advance(16 * 60)  # idle timeout (30 min) is not hit; snapshot TTL is
    # sign back in is not needed: the session was touched by the 14-minute read
    assert get(client, f"/programs?limit=1&cursor={cur}").status_code == 400


def test_no_snapshot_is_kept_for_single_page_lists(db, client):
    seed(client, 2)
    for _ in range(100):
        get(client, "/programs")
    assert db.fetchone("SELECT COUNT(*) FROM snapshots")[0] == 0


def test_max_snapshots_constant_matches_docs():
    assert errors.MAX_SNAPSHOTS == 32 and service_module is not None
