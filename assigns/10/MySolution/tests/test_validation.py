"""Missing, wrongly typed, blank, oversized and unknown fields; duplicates; limits."""

import pytest

from helpers import (
    add_case, case_body, error_of, etag, get, make_collection, make_program, post, put,
)
from studio_db import errors, service as service_module

LONG_NAME = "n" * (errors.MAX_NAME_CHARS + 1)
LONG_SOURCE = "s" * (errors.MAX_SOURCE_CHARS + 1)
LONG_DESC = "d" * (errors.MAX_DESCRIPTION_CHARS + 1)


def assert_invalid(response, field=None):
    assert response.status_code == 400, response.get_data(as_text=True)
    err = error_of(response)
    assert err["code"] == "invalid_request"
    if field is not None:
        assert err["field"] == field


# ---- programs -------------------------------------------------------------

@pytest.mark.parametrize(
    "body,field",
    [
        ({}, "name"),
        ({"name": "a"}, "source"),
        ({"source": "1"}, "name"),
        ({"name": 5, "source": "1"}, "name"),
        ({"name": None, "source": "1"}, "name"),
        ({"name": "a", "source": 5}, "source"),
        ({"name": "a", "source": ["1"]}, "source"),
        ({"name": "a", "source": "1", "description": 7}, "description"),
        ({"name": "a", "source": "1", "description": None}, "description"),
        ({"name": "", "source": "1"}, "name"),
        ({"name": "   \t\n", "source": "1"}, "name"),
        ({"name": "a", "source": ""}, "source"),
        ({"name": "a", "source": "  \n "}, "source"),
        ({"name": LONG_NAME, "source": "1"}, "name"),
        ({"name": "a", "source": LONG_SOURCE}, "source"),
        ({"name": "a", "source": "1", "description": LONG_DESC}, "description"),
        ({"name": "a", "source": "1", "extra": 1}, "extra"),
        ({"name": "a", "source": "1", "id": "mine"}, "id"),
        ({"name": "a", "source": "1", "revision": 5}, "revision"),
        ({"name": "a", "source": "1", "created_at": "x"}, "created_at"),
        ({"name": "a", "source": "1", "updated_at": "x"}, "updated_at"),
    ],
)
def test_program_create_rejects_invalid_body(client, body, field):
    assert_invalid(post(client, "/programs", body), field)
    assert get(client, "/programs").get_json()["items"] == []  # nothing created


def test_program_limits_are_inclusive(client):
    ok = post(
        client, "/programs",
        {
            "name": "n" * errors.MAX_NAME_CHARS,
            "source": "s" * errors.MAX_SOURCE_CHARS,
            "description": "d" * errors.MAX_DESCRIPTION_CHARS,
        },
    )
    assert ok.status_code == 201


def test_name_length_is_measured_after_trimming(client):
    name = "  " + "n" * errors.MAX_NAME_CHARS + "  "
    assert post(client, "/programs", {"name": name, "source": "1"}).status_code == 201


def test_program_update_validation_and_no_partial_change(client):
    p = make_program(client, name="orig", source="1", description="d")
    base = f"/programs/{p['id']}"
    for body in ({"name": "x"}, {"name": "x", "source": ""}, {"name": "x", "source": "1", "zzz": 1}):
        assert_invalid(put(client, base, body, 1))
    assert get(client, base).get_json() == {"program": p}


# ---- collections ----------------------------------------------------------

@pytest.mark.parametrize(
    "body,field",
    [
        ({}, "name"),
        ({"name": 1}, "name"),
        ({"name": " "}, "name"),
        ({"name": LONG_NAME}, "name"),
        ({"name": "c", "description": 3}, "description"),
        ({"name": "c", "description": LONG_DESC}, "description"),
        ({"name": "c", "cases": []}, "cases"),
        ({"name": "c", "source": "1"}, "source"),
        ({"name": "c", "revision": 1}, "revision"),
    ],
)
def test_collection_create_rejects_invalid_body(client, body, field):
    assert_invalid(post(client, "/collections", body), field)


def test_collection_update_rejects_cases_field(client):
    c = add_case(client, make_collection(client), name="a")
    r = put(client, f"/collections/{c['id']}", {"name": "c", "cases": []}, c["revision"])
    assert_invalid(r, "cases")
    assert get(client, f"/collections/{c['id']}").get_json()["collection"] == c


# ---- cases ----------------------------------------------------------------

BAD_CASES = [
    ({"source": "1", "expected": {"kind": "value", "value": "1"}}, "name"),
    ({"name": "t", "expected": {"kind": "value", "value": "1"}}, "source"),
    ({"name": "t", "source": "1"}, "expected"),
    ({"name": "", "source": "1", "expected": {"kind": "value", "value": "1"}}, "name"),
    ({"name": "t", "source": "", "expected": {"kind": "value", "value": "1"}}, "source"),
    ({"name": "t", "source": 1, "expected": {"kind": "value", "value": "1"}}, "source"),
    ({"name": "t", "source": "1", "expected": "3"}, "expected"),
    ({"name": "t", "source": "1", "expected": None}, "expected"),
    ({"name": "t", "source": "1", "expected": []}, "expected"),
    ({"name": "t", "source": "1", "expected": {}}, "expected.kind"),
    ({"name": "t", "source": "1", "expected": {"kind": "other"}}, "expected.kind"),
    ({"name": "t", "source": "1", "expected": {"kind": 3}}, "expected.kind"),
    ({"name": "t", "source": "1", "expected": {"kind": "value"}}, "expected.value"),
    ({"name": "t", "source": "1", "expected": {"kind": "value", "value": 3}}, "expected.value"),
    ({"name": "t", "source": "1", "expected": {"kind": "value", "value": None}}, "expected.value"),
    ({"name": "t", "source": "1", "expected": {"kind": "value", "value": "3", "x": 1}}, "expected.x"),
    ({"name": "t", "source": "1", "expected": {"kind": "value", "value": "v" * (errors.MAX_EXPECTED_VALUE_CHARS + 1)}}, "expected.value"),
    ({"name": "t", "source": "1", "expected": {"kind": "error"}}, "expected.category"),
    ({"name": "t", "source": "1", "expected": {"kind": "error", "category": "runtime"}}, "expected.category"),
    ({"name": "t", "source": "1", "expected": {"kind": "error", "category": 1}}, "expected.category"),
    ({"name": "t", "source": "1", "expected": {"kind": "error", "category": ["syntax"]}}, "expected.category"),
    ({"name": "t", "source": "1", "expected": {"kind": "error", "category": "syntax", "value": "1"}}, "expected.value"),
    ({"name": "t", "source": "1", "expected": {"kind": "value", "value": "1"}, "extra": 1}, "extra"),
    ({"name": "t", "source": "1", "expected": {"kind": "value", "value": "1"}, "id": "x"}, "id"),
    ({"name": "t", "source": "1", "expected": {"kind": "value", "value": "1"}, "description": 1}, "description"),
]


@pytest.mark.parametrize("body,field", BAD_CASES)
def test_add_case_rejects_invalid_body_without_change(client, body, field):
    c = make_collection(client)
    r = post(client, f"/collections/{c['id']}/cases", body, **{"If-Match": etag(1)})
    assert_invalid(r, field)
    assert get(client, f"/collections/{c['id']}").get_json()["collection"] == c


@pytest.mark.parametrize("body,field", BAD_CASES)
def test_update_case_rejects_invalid_body_without_change(client, body, field):
    c = add_case(client, make_collection(client), name="keep")
    r = put(client, f"/collections/{c['id']}/cases/{c['cases'][0]['id']}", body, 2)
    assert_invalid(r, field)
    assert get(client, f"/collections/{c['id']}").get_json()["collection"] == c


# ---- If-Match syntax ------------------------------------------------------

@pytest.mark.parametrize("value", ["3", '"x"', '""', "W/\"1\"", "*", '"1" "2"', '"-1"', '"1.0"'])
def test_malformed_if_match_is_400(client, value):
    p = make_program(client)
    r = put(client, f"/programs/{p['id']}", {"name": "p", "source": "1"}, None,
            **{"If-Match": value})
    assert_invalid(r, "If-Match")


# ---- duplicates -----------------------------------------------------------

def test_duplicate_program_name_is_409(client):
    make_program(client, name="dup")
    r = post(client, "/programs", {"name": "dup", "source": "2"})
    assert r.status_code == 409 and error_of(r)["code"] == "duplicate_name"


def test_duplicate_detected_after_trimming(client):
    make_program(client, name="dup")
    r = post(client, "/programs", {"name": "  dup  ", "source": "2"})
    assert r.status_code == 409 and error_of(r)["code"] == "duplicate_name"


def test_names_are_case_sensitive(client):
    make_program(client, name="Dup")
    assert post(client, "/programs", {"name": "dup", "source": "1"}).status_code == 201


def test_update_to_another_programs_name_is_409_and_unchanged(client):
    make_program(client, name="a")
    b = make_program(client, name="b")
    r = put(client, f"/programs/{b['id']}", {"name": " a ", "source": "z"}, 1)
    assert r.status_code == 409 and error_of(r)["code"] == "duplicate_name"
    assert get(client, f"/programs/{b['id']}").get_json() == {"program": b}


def test_duplicate_collection_name_is_409(client):
    make_collection(client, name="dup")
    r = post(client, "/collections", {"name": "dup"})
    assert r.status_code == 409 and error_of(r)["code"] == "duplicate_name"
    other = make_collection(client, name="other")
    r = put(client, f"/collections/{other['id']}", {"name": "dup"}, 1)
    assert r.status_code == 409


def test_duplicate_case_name_within_collection_is_409(client):
    c = add_case(client, make_collection(client), name="dup")
    r = post(client, f"/collections/{c['id']}/cases", case_body(name=" dup "),
             **{"If-Match": etag(2)})
    assert r.status_code == 409 and error_of(r)["code"] == "duplicate_name"
    assert get(client, f"/collections/{c['id']}").get_json()["collection"] == c


def test_update_case_to_sibling_name_is_409(client):
    c = add_case(client, add_case(client, make_collection(client), name="a"), name="b")
    r = put(client, f"/collections/{c['id']}/cases/{c['cases'][1]['id']}",
            case_body(name="a"), 3)
    assert r.status_code == 409 and error_of(r)["code"] == "duplicate_name"
    assert get(client, f"/collections/{c['id']}").get_json()["collection"] == c


def test_equal_names_across_kinds_and_collections_are_allowed(client):
    make_program(client, name="same")
    c1 = make_collection(client, name="same")
    c2 = make_collection(client, name="other")
    add_case(client, c1, name="same")
    add_case(client, c2, name="same")


# ---- capacity limits ------------------------------------------------------

def test_case_capacity_limit_is_409(client, monkeypatch):
    monkeypatch.setattr("studio_db.service.MAX_CASES_PER_COLLECTION", 2)
    c = make_collection(client)
    c = add_case(client, add_case(client, c, name="1"), name="2")
    r = post(client, f"/collections/{c['id']}/cases", case_body(name="3"),
             **{"If-Match": etag(c["revision"])})
    assert r.status_code == 409 and error_of(r)["code"] == "capacity_limit"
    assert get(client, f"/collections/{c['id']}").get_json()["collection"] == c


def test_program_capacity_limit_is_409(client, monkeypatch):
    monkeypatch.setitem(service_module._MAX_RECORDS, "program", 2)
    make_program(client, name="1")
    make_program(client, name="2")
    r = post(client, "/programs", {"name": "3", "source": "1"})
    assert r.status_code == 409 and error_of(r)["code"] == "capacity_limit"
    assert len(get(client, "/programs").get_json()["items"]) == 2


def test_collection_capacity_limit_is_409(client, monkeypatch):
    monkeypatch.setitem(service_module._MAX_RECORDS, "collection", 1)
    make_collection(client, name="1")
    r = post(client, "/collections", {"name": "2"})
    assert r.status_code == 409 and error_of(r)["code"] == "capacity_limit"


def test_real_case_limit_is_200(client):
    c = make_collection(client)
    for i in range(errors.MAX_CASES_PER_COLLECTION):
        c = add_case(client, c, name=f"c{i}")
    r = post(client, f"/collections/{c['id']}/cases", case_body(name="over"),
             **{"If-Match": etag(c["revision"])})
    assert r.status_code == 409 and error_of(r)["code"] == "capacity_limit"
