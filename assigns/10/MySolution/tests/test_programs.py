"""Program CRUD, representation, names."""

import re

from helpers import API, delete, error_of, etag, get, make_program, post, put

ISO_UTC = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$")


def test_create_returns_201_full_representation(client):
    r = post(client, "/programs", {"name": "fact", "source": "6", "description": "d"})
    assert r.status_code == 201
    assert r.mimetype == "application/json"
    p = r.get_json()["program"]
    assert set(p) == {
        "id", "name", "source", "description", "created_at", "updated_at", "revision",
    }
    assert p["name"] == "fact" and p["source"] == "6" and p["description"] == "d"
    assert p["revision"] == 1
    assert isinstance(p["id"], str) and p["id"]
    assert ISO_UTC.match(p["created_at"]) and ISO_UTC.match(p["updated_at"])
    assert r.headers["ETag"] == etag(1)
    assert r.headers["Location"] == f"{API}/programs/{p['id']}"


def test_description_defaults_to_empty(client):
    assert make_program(client)["description"] == ""
    r = post(client, "/programs", {"name": "b", "source": "1", "description": ""})
    assert r.get_json()["program"]["description"] == ""


def test_ids_are_unique(client):
    ids = {make_program(client, name=f"p{i}")["id"] for i in range(30)}
    assert len(ids) == 30


def test_get_returns_program_and_etag(client):
    p = make_program(client)
    r = get(client, f"/programs/{p['id']}")
    assert r.status_code == 200
    assert r.get_json() == {"program": p}
    assert r.headers["ETag"] == etag(1)


def test_get_unknown_is_404(client):
    r = get(client, "/programs/nope")
    assert r.status_code == 404
    assert error_of(r)["code"] == "record_not_found"


def test_name_is_trimmed_and_returned_trimmed(client):
    p = make_program(client, name="  spaced \n")
    assert p["name"] == "spaced"
    assert get(client, f"/programs/{p['id']}").get_json()["program"]["name"] == "spaced"


def test_source_is_stored_exactly(client):
    src = "  let x = 1\n\n  in x  \n"
    p = make_program(client, source=src)
    assert get(client, f"/programs/{p['id']}").get_json()["program"]["source"] == src


def test_unicode_round_trip(client):
    p = make_program(client, name="λ-программа", source="λx. x ✓", description="日本語")
    got = get(client, f"/programs/{p['id']}").get_json()["program"]
    assert got["name"] == "λ-программа" and got["source"] == "λx. x ✓"
    assert got["description"] == "日本語"


def test_update_increments_revision_and_etag(client):
    p = make_program(client)
    r = put(client, f"/programs/{p['id']}", {"name": "q", "source": "2"}, 1)
    assert r.status_code == 200
    q = r.get_json()["program"]
    assert q["revision"] == 2 and r.headers["ETag"] == etag(2)
    assert q["name"] == "q" and q["source"] == "2"
    assert q["id"] == p["id"] and q["created_at"] == p["created_at"]
    assert q["updated_at"] >= p["updated_at"]
    assert get(client, f"/programs/{p['id']}").get_json() == {"program": q}


def test_update_without_description_resets_it(client):
    p = make_program(client, description="keep?")
    q = put(client, f"/programs/{p['id']}", {"name": "p", "source": "1"}, 1).get_json()
    assert q["program"]["description"] == ""


def test_update_with_own_name_is_allowed(client):
    p = make_program(client, name="same")
    r = put(client, f"/programs/{p['id']}", {"name": "same", "source": "9"}, 1)
    assert r.status_code == 200


def test_successive_updates_increment_by_one(client):
    p = make_program(client)
    for expected in (2, 3, 4):
        r = put(
            client, f"/programs/{p['id']}", {"name": "p", "source": str(expected)},
            expected - 1,
        )
        assert r.get_json()["program"]["revision"] == expected


def test_update_unknown_is_404_even_without_or_with_stale_if_match(client):
    body = {"name": "p", "source": "1"}
    assert put(client, "/programs/nope", body, None).status_code == 404
    assert put(client, "/programs/nope", body, 99).status_code == 404
    assert put(client, "/programs/nope", body, None, **{"If-Match": "junk"}).status_code == 404


def test_delete_returns_204_and_removes(client):
    p = make_program(client)
    r = delete(client, f"/programs/{p['id']}", 1)
    assert r.status_code == 204 and r.get_data() == b""
    assert get(client, f"/programs/{p['id']}").status_code == 404
    assert get(client, "/programs").get_json()["items"] == []


def test_delete_unknown_is_404_even_without_if_match(client):
    assert delete(client, "/programs/nope").status_code == 404
    assert delete(client, "/programs/nope", 5).status_code == 404


def test_delete_twice_second_is_404(client):
    p = make_program(client)
    assert delete(client, f"/programs/{p['id']}", 1).status_code == 204
    assert delete(client, f"/programs/{p['id']}", 1).status_code == 404


def test_delete_after_update_uses_new_revision(client):
    p = make_program(client)
    put(client, f"/programs/{p['id']}", {"name": "p", "source": "2"}, 1)
    assert delete(client, f"/programs/{p['id']}", 1).status_code == 409
    assert delete(client, f"/programs/{p['id']}", 2).status_code == 204


def test_name_reusable_after_delete(client):
    p = make_program(client, name="again")
    delete(client, f"/programs/{p['id']}", 1)
    assert make_program(client, name="again")["revision"] == 1


def test_list_is_in_creation_order(client):
    names = ["zeta", "alpha", "mid"]
    for n in names:
        make_program(client, name=n)
    items = get(client, "/programs").get_json()["items"]
    assert [i["name"] for i in items] == names


def test_update_does_not_reorder_list(client):
    a = make_program(client, name="a")
    make_program(client, name="b")
    put(client, f"/programs/{a['id']}", {"name": "a2", "source": "x"}, 1)
    items = get(client, "/programs").get_json()["items"]
    assert [i["name"] for i in items] == ["a2", "b"]
