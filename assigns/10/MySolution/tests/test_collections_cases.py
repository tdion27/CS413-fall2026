"""Collection CRUD and ordered test cases."""

from helpers import (
    SYNTAX, TYPE_ERR, VALUE_3, add_case, case_body, delete, error_of, etag, get,
    make_collection, post, put,
)


def test_create_collection_representation(client):
    r = post(client, "/collections", {"name": "arith", "description": "d"})
    assert r.status_code == 201
    c = r.get_json()["collection"]
    assert set(c) == {
        "id", "name", "description", "created_at", "updated_at", "revision", "cases",
    }
    assert c["revision"] == 1 and c["cases"] == []
    assert r.headers["ETag"] == etag(1)
    assert r.headers["Location"].endswith(f"/collections/{c['id']}")


def test_get_collection_includes_cases_and_etag(client):
    c = add_case(client, make_collection(client), name="one")
    r = get(client, f"/collections/{c['id']}")
    assert r.status_code == 200 and r.headers["ETag"] == etag(2)
    assert r.get_json() == {"collection": c}


def test_get_unknown_collection_is_404(client):
    assert get(client, "/collections/nope").status_code == 404


def test_update_collection_metadata_only_keeps_cases(client):
    c = add_case(client, add_case(client, make_collection(client), name="a"), name="b")
    r = put(client, f"/collections/{c['id']}", {"name": "renamed", "description": "x"}, 3)
    assert r.status_code == 200
    u = r.get_json()["collection"]
    assert u["name"] == "renamed" and u["description"] == "x"
    assert u["revision"] == 4 and r.headers["ETag"] == etag(4)
    assert u["cases"] == c["cases"]


def test_delete_collection_204(client):
    c = make_collection(client)
    assert delete(client, f"/collections/{c['id']}", 1).status_code == 204
    assert get(client, f"/collections/{c['id']}").status_code == 404


def test_add_case_appends_and_bumps_revision(client):
    c = make_collection(client)
    r = post(
        client, f"/collections/{c['id']}/cases",
        case_body(name="add", description="adds"), **{"If-Match": etag(1)},
    )
    assert r.status_code == 201
    out = r.get_json()["collection"]
    assert out["revision"] == 2 and r.headers["ETag"] == etag(2)
    (case,) = out["cases"]
    assert set(case) == {"id", "name", "source", "expected", "description"}
    assert case["name"] == "add" and case["expected"] == VALUE_3
    assert case["description"] == "adds" and isinstance(case["id"], str)


def test_cases_keep_insertion_order(client):
    c = make_collection(client)
    for n in ["z", "a", "m", "b"]:
        c = add_case(client, c, name=n)
    assert [x["name"] for x in c["cases"]] == ["z", "a", "m", "b"]
    got = get(client, f"/collections/{c['id']}").get_json()["collection"]
    assert [x["name"] for x in got["cases"]] == ["z", "a", "m", "b"]
    assert got["revision"] == 5


def test_case_ids_unique_within_collection(client):
    c = make_collection(client)
    for i in range(20):
        c = add_case(client, c, name=f"c{i}")
    ids = [x["id"] for x in c["cases"]]
    assert len(set(ids)) == 20


def test_all_expected_variants_round_trip(client):
    c = make_collection(client)
    c = add_case(client, c, name="v", expected=VALUE_3)
    c = add_case(client, c, name="s", expected=SYNTAX)
    c = add_case(client, c, name="t", expected=TYPE_ERR)
    c = add_case(client, c, name="empty", expected={"kind": "value", "value": ""})
    assert [x["expected"] for x in c["cases"]] == [
        VALUE_3, SYNTAX, TYPE_ERR, {"kind": "value", "value": ""},
    ]


def test_update_case_in_place_keeps_id_and_position(client):
    c = make_collection(client)
    for n in ["a", "b", "c"]:
        c = add_case(client, c, name=n)
    mid = c["cases"][1]
    r = put(
        client, f"/collections/{c['id']}/cases/{mid['id']}",
        case_body(name="B", source="9", expected=TYPE_ERR, description="new"), c["revision"],
    )
    assert r.status_code == 200
    out = r.get_json()["collection"]
    assert out["revision"] == c["revision"] + 1 and r.headers["ETag"] == etag(out["revision"])
    assert [x["name"] for x in out["cases"]] == ["a", "B", "c"]
    assert out["cases"][1] == {
        "id": mid["id"], "name": "B", "source": "9", "expected": TYPE_ERR,
        "description": "new",
    }
    assert out["cases"][0] == c["cases"][0] and out["cases"][2] == c["cases"][2]


def test_update_case_may_keep_its_own_name(client):
    c = add_case(client, make_collection(client), name="same")
    r = put(
        client, f"/collections/{c['id']}/cases/{c['cases'][0]['id']}",
        case_body(name="same", source="2"), 2,
    )
    assert r.status_code == 200


def test_delete_case_preserves_order_and_bumps_revision(client):
    c = make_collection(client)
    for n in ["a", "b", "c"]:
        c = add_case(client, c, name=n)
    mid = c["cases"][1]["id"]
    r = delete(client, f"/collections/{c['id']}/cases/{mid}", c["revision"])
    assert r.status_code == 200
    out = r.get_json()["collection"]
    assert [x["name"] for x in out["cases"]] == ["a", "c"]
    assert out["revision"] == c["revision"] + 1
    assert r.headers["ETag"] == etag(out["revision"])
    assert get(client, f"/collections/{c['id']}").get_json()["collection"] == out


def test_case_ops_on_unknown_collection_are_404(client):
    assert post(client, "/collections/nope/cases", case_body()).status_code == 404
    assert put(client, "/collections/nope/cases/x", case_body(), None).status_code == 404
    assert delete(client, "/collections/nope/cases/x").status_code == 404


def test_case_ops_on_unknown_case_are_404_regardless_of_if_match(client):
    c = add_case(client, make_collection(client), name="a")
    base = f"/collections/{c['id']}/cases/nope"
    assert put(client, base, case_body(), None).status_code == 404
    assert put(client, base, case_body(), 99).status_code == 404
    assert delete(client, base).status_code == 404
    assert delete(client, base, 99).status_code == 404
    assert error_of(delete(client, base, 2))["code"] == "record_not_found"
    # nothing changed
    assert get(client, f"/collections/{c['id']}").get_json()["collection"] == c


def test_case_ids_are_scoped_to_their_collection(client):
    a = add_case(client, make_collection(client, name="A"), name="t")
    b = make_collection(client, name="B")
    r = delete(client, f"/collections/{b['id']}/cases/{a['cases'][0]['id']}", 1)
    assert r.status_code == 404


def test_collection_list_entries_include_ordered_cases(client):
    c = add_case(client, add_case(client, make_collection(client), name="x"), name="y")
    items = get(client, "/collections").get_json()["items"]
    assert items == [c]
    assert [x["name"] for x in items[0]["cases"]] == ["x", "y"]
