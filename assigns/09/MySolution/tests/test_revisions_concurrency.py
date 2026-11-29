"""Revisions, ETag/If-Match, conflicts, atomicity, concurrency, delete semantics."""

import threading

from helpers import (
    add_case, case_body, delete, error_of, etag, get, make_collection, make_program,
    post, put,
)

BODY = {"name": "p", "source": "v2"}


# ---- preconditions --------------------------------------------------------

def test_missing_if_match_is_428_and_changes_nothing(client):
    p = make_program(client)
    for r in (
        put(client, f"/programs/{p['id']}", BODY, None),
        delete(client, f"/programs/{p['id']}"),
    ):
        assert r.status_code == 428
        assert r.mimetype == "application/json"
        assert error_of(r)["code"] == "precondition_required"
    assert get(client, f"/programs/{p['id']}").get_json() == {"program": p}


def test_missing_if_match_428_for_collections_and_cases(client):
    c = add_case(client, make_collection(client), name="a")
    cid, tid = c["id"], c["cases"][0]["id"]
    assert put(client, f"/collections/{cid}", {"name": "x"}, None).status_code == 428
    assert delete(client, f"/collections/{cid}").status_code == 428
    assert post(client, f"/collections/{cid}/cases", case_body(name="b")).status_code == 428
    assert put(client, f"/collections/{cid}/cases/{tid}", case_body(), None).status_code == 428
    assert delete(client, f"/collections/{cid}/cases/{tid}").status_code == 428
    assert get(client, f"/collections/{cid}").get_json()["collection"] == c


def test_428_precedes_body_validation_but_404_precedes_428(client):
    p = make_program(client)
    r = put(client, f"/programs/{p['id']}", {"bogus": 1}, None)
    assert r.status_code == 428
    assert put(client, "/programs/nope", {"bogus": 1}, None).status_code == 404


def test_stale_revision_is_409_with_current_revision(client):
    p = make_program(client)
    assert put(client, f"/programs/{p['id']}", BODY, 1).status_code == 200
    r = put(client, f"/programs/{p['id']}", {"name": "p", "source": "v3"}, 1)
    assert r.status_code == 409 and r.mimetype == "application/json"
    err = error_of(r)
    assert err["code"] == "revision_conflict" and err["current_revision"] == 2
    got = get(client, f"/programs/{p['id']}").get_json()["program"]
    assert got["source"] == "v2" and got["revision"] == 2


def test_future_revision_is_also_a_conflict(client):
    p = make_program(client)
    r = put(client, f"/programs/{p['id']}", BODY, 7)
    assert r.status_code == 409 and error_of(r)["current_revision"] == 1


def test_stale_delete_is_409_and_keeps_record(client):
    p = make_program(client)
    put(client, f"/programs/{p['id']}", BODY, 1)
    r = delete(client, f"/programs/{p['id']}", 1)
    assert r.status_code == 409 and error_of(r)["current_revision"] == 2
    assert get(client, f"/programs/{p['id']}").status_code == 200


def test_stale_collection_and_case_mutations_are_409(client):
    c = add_case(client, make_collection(client), name="a")  # revision 2
    cid, tid = c["id"], c["cases"][0]["id"]
    stale = 1
    results = [
        put(client, f"/collections/{cid}", {"name": "x"}, stale),
        delete(client, f"/collections/{cid}", stale),
        post(client, f"/collections/{cid}/cases", case_body(name="b"),
             **{"If-Match": etag(stale)}),
        put(client, f"/collections/{cid}/cases/{tid}", case_body(name="z"), stale),
        delete(client, f"/collections/{cid}/cases/{tid}", stale),
    ]
    for r in results:
        assert r.status_code == 409
        err = error_of(r)
        assert err["code"] == "revision_conflict" and err["current_revision"] == 2
    assert get(client, f"/collections/{cid}").get_json()["collection"] == c


def test_conflict_checked_before_body_validation(client):
    p = make_program(client)
    put(client, f"/programs/{p['id']}", BODY, 1)
    r = put(client, f"/programs/{p['id']}", {"bogus": 1}, 1)
    assert r.status_code == 409


# ---- revision arithmetic --------------------------------------------------

def test_every_case_mutation_bumps_collection_revision_by_one(client):
    c = make_collection(client)
    assert c["revision"] == 1
    c = add_case(client, c, name="a")
    assert c["revision"] == 2
    tid = c["cases"][0]["id"]
    c = put(client, f"/collections/{c['id']}/cases/{tid}", case_body(name="a2"), 2).get_json()["collection"]
    assert c["revision"] == 3
    c = delete(client, f"/collections/{c['id']}/cases/{tid}", 3).get_json()["collection"]
    assert c["revision"] == 4 and c["cases"] == []


def test_failed_mutations_do_not_change_revision_or_timestamps(client):
    c = add_case(client, make_collection(client), name="a")
    cid = c["id"]
    post(client, f"/collections/{cid}/cases", case_body(name="a"), **{"If-Match": etag(2)})  # dup
    post(client, f"/collections/{cid}/cases", {"bad": 1}, **{"If-Match": etag(2)})  # invalid
    post(client, f"/collections/{cid}/cases", case_body(name="b"), **{"If-Match": etag(1)})  # stale
    after = get(client, f"/collections/{cid}")
    assert after.get_json()["collection"] == c
    assert after.headers["ETag"] == etag(2)


def test_updated_at_changes_created_at_does_not(client):
    p = make_program(client)
    q = put(client, f"/programs/{p['id']}", BODY, 1).get_json()["program"]
    assert q["created_at"] == p["created_at"] and q["updated_at"] > p["updated_at"]


# ---- concurrency ----------------------------------------------------------

def _race(n, action):
    barrier = threading.Barrier(n)
    results = [None] * n

    def worker(i):
        barrier.wait()
        results[i] = action(i)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return results


def test_concurrent_updates_same_revision_exactly_one_wins(app):
    client = app.test_client()
    p = make_program(client)
    results = _race(
        8,
        lambda i: app.test_client().put(
            f"/api/v1/programs/{p['id']}",
            json={"name": "p", "source": f"writer-{i}"},
            headers={"If-Match": etag(1)},
        ),
    )
    codes = sorted(r.status_code for r in results)
    assert codes == [200] + [409] * 7
    winner = next(r for r in results if r.status_code == 200).get_json()["program"]
    final = get(client, f"/programs/{p['id']}").get_json()["program"]
    assert final == winner and final["revision"] == 2
    for r in results:
        if r.status_code == 409:
            assert error_of(r)["current_revision"] == 2


def test_concurrent_deletes_exactly_one_succeeds(app):
    client = app.test_client()
    p = make_program(client)
    results = _race(
        6,
        lambda i: app.test_client().delete(
            f"/api/v1/programs/{p['id']}", headers={"If-Match": etag(1)}
        ),
    )
    codes = sorted(r.status_code for r in results)
    assert codes == [204] + [404] * 5


def test_concurrent_update_and_delete_same_revision(app):
    # update first -> delete is 409; delete first -> update finds no record (404)
    client = app.test_client()
    p = make_program(client)

    def act(i):
        c = app.test_client()
        if i == 0:
            return c.put(f"/api/v1/programs/{p['id']}", json=BODY, headers={"If-Match": etag(1)})
        return c.delete(f"/api/v1/programs/{p['id']}", headers={"If-Match": etag(1)})

    a, b = _race(2, act)
    assert sorted([a.status_code, b.status_code]) in ([200, 404], [204, 404], [204, 409])


def test_concurrent_case_adds_same_collection_revision(app):
    client = app.test_client()
    c = make_collection(client)
    results = _race(
        8,
        lambda i: app.test_client().post(
            f"/api/v1/collections/{c['id']}/cases",
            json=case_body(name=f"t{i}"),
            headers={"If-Match": etag(1)},
        ),
    )
    assert sorted(r.status_code for r in results) == [201] + [409] * 7
    final = get(client, f"/collections/{c['id']}").get_json()["collection"]
    assert final["revision"] == 2 and len(final["cases"]) == 1


def test_concurrent_creates_with_same_name_only_one_succeeds(app):
    results = _race(
        8,
        lambda i: app.test_client().post(
            "/api/v1/programs", json={"name": "same", "source": str(i)}
        ),
    )
    assert sorted(r.status_code for r in results) == [201] + [409] * 7
    assert len(get(app.test_client(), "/programs").get_json()["items"]) == 1


def test_retried_updates_after_conflict_serialise_without_lost_updates(app):
    """Each writer retries on 409 using the fresh revision; all N writes land."""
    client = app.test_client()
    p = make_program(client)
    n = 6

    def writer(i):
        c = app.test_client()
        while True:
            cur = c.get(f"/api/v1/programs/{p['id']}")
            r = c.put(
                f"/api/v1/programs/{p['id']}",
                json={"name": "p", "source": f"w{i}"},
                headers={"If-Match": cur.headers["ETag"]},
            )
            if r.status_code == 200:
                return r.get_json()["program"]["revision"]
            assert r.status_code == 409

    revs = _race(n, writer)
    assert sorted(revs) == list(range(2, n + 2))  # no revision lost or duplicated
    assert get(client, f"/programs/{p['id']}").get_json()["program"]["revision"] == n + 1


# ---- deletion semantics ---------------------------------------------------

def test_deleting_collection_removes_cases_and_ids_do_not_resurface(client):
    c = add_case(client, add_case(client, make_collection(client), name="a"), name="b")
    ids = [x["id"] for x in c["cases"]]
    assert delete(client, f"/collections/{c['id']}", c["revision"]).status_code == 204
    assert get(client, f"/collections/{c['id']}").status_code == 404
    assert get(client, "/collections").get_json()["items"] == []
    for tid in ids:
        assert put(client, f"/collections/{c['id']}/cases/{tid}", case_body(), 1).status_code == 404
    again = make_collection(client, name=c["name"])  # same name, brand-new record
    assert again["id"] != c["id"] and again["cases"] == []


def test_deleting_program_leaves_case_snapshots_unchanged(client):
    p = make_program(client, name="prog", source="1 + 2")
    c = add_case(client, make_collection(client), name="snap", source=p["source"])
    before = get(client, f"/collections/{c['id']}").get_json()["collection"]
    assert delete(client, f"/programs/{p['id']}", 1).status_code == 204
    after = get(client, f"/collections/{c['id']}")
    assert after.get_json()["collection"] == before
    assert after.headers["ETag"] == etag(before["revision"])
    assert after.get_json()["collection"]["cases"][0]["source"] == "1 + 2"


def test_editing_program_does_not_change_case_snapshots(client):
    p = make_program(client, name="prog", source="1 + 2")
    c = add_case(client, make_collection(client), name="snap", source=p["source"])
    put(client, f"/programs/{p['id']}", {"name": "prog", "source": "99"}, 1)
    got = get(client, f"/collections/{c['id']}").get_json()["collection"]
    assert got == c and got["cases"][0]["source"] == "1 + 2"


def test_deleting_one_collection_does_not_touch_another(client):
    a = add_case(client, make_collection(client, name="A"), name="t")
    b = add_case(client, make_collection(client, name="B"), name="t")
    delete(client, f"/collections/{a['id']}", a["revision"])
    assert get(client, f"/collections/{b['id']}").get_json()["collection"] == b
