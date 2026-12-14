"""Every real response body validates against schema/openapi.yaml."""

import copy
from pathlib import Path

import jsonschema
import pytest
import yaml

from helpers import add_case, case_body, delete, etag, get, make_collection, make_program, post, put

SPEC = yaml.safe_load((Path(__file__).resolve().parent.parent / "schema" / "openapi.yaml").read_text())


def _json_schema(node):
    """OpenAPI 3.0 -> plain JSON Schema: turn `nullable: true` into a type union."""
    if isinstance(node, dict):
        node = {k: _json_schema(v) for k, v in node.items()}
        if node.pop("nullable", False) and "type" in node:
            node["type"] = [node["type"], "null"]
    elif isinstance(node, list):
        node = [_json_schema(v) for v in node]
    return node


COMPONENTS = _json_schema(copy.deepcopy(SPEC["components"]["schemas"]))


def validate(instance, name):
    schema = {"$ref": f"#/components/schemas/{name}", "components": {"schemas": COMPONENTS}}
    jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    ).validate(instance)


def test_spec_is_structurally_sound():
    assert SPEC["openapi"].startswith("3.0")
    for path, item in SPEC["paths"].items():
        for method in ("get", "post", "put", "delete"):
            if method in item:
                assert "responses" in item[method], (path, method)


def test_documented_routes_match_the_implementation(app):
    served = {(r.rule.replace("<", "{").replace(">", "}").replace("program_id", "id")
               .replace("collection_id", "id"), m)
              for r in app.url_map.iter_rules() for m in r.methods if m in {"GET", "POST", "PUT", "DELETE"}}
    served = {(p.removeprefix("/api/v1"), m.lower()) for p, m in served if p.startswith("/api/v1")}
    documented = {(p, m) for p, item in SPEC["paths"].items() for m in item if m in {"get", "post", "put", "delete"}}
    assert served == documented


def test_responses_conform(client):
    validate(get(client, "/health").get_json(), "Health")
    p = post(client, "/programs", {"name": "p", "source": "1"}).get_json()
    validate(p, "ProgramEnvelope")
    validate(put(client, f"/programs/{p['program']['id']}", {"name": "p", "source": "2"}, 1).get_json(), "ProgramEnvelope")
    validate(get(client, "/programs").get_json(), "ProgramPage")

    c = make_collection(client, description="d")
    for expected in ({"kind": "value", "value": "3"}, {"kind": "error", "category": "syntax"},
                     {"kind": "error", "category": "type"}):
        c = add_case(client, c, name=expected.get("category", "v"), expected=expected)
    validate({"collection": c}, "CollectionEnvelope")
    validate(get(client, f"/collections/{c['id']}").get_json(), "CollectionEnvelope")
    validate(get(client, "/collections").get_json(), "CollectionPage")
    updated = put(client, f"/collections/{c['id']}/cases/{c['cases'][0]['id']}", case_body(name="z"), c["revision"])
    validate(updated.get_json(), "CollectionEnvelope")
    removed = delete(client, f"/collections/{c['id']}/cases/{c['cases'][1]['id']}", c["revision"] + 1)
    validate(removed.get_json(), "CollectionEnvelope")


def test_paged_responses_conform_with_cursor(client):
    for i in range(3):
        make_program(client, name=f"p{i}")
    first = get(client, "/programs?limit=2").get_json()
    validate(first, "ProgramPage")
    assert first["next_cursor"] is not None
    validate(get(client, f"/programs?limit=2&cursor={first['next_cursor']}").get_json(), "ProgramPage")


@pytest.mark.parametrize("make", [
    lambda c: post(c, "/programs", {"name": "x"}),                                  # 400 + field
    lambda c: get(c, "/programs/none"),                                              # 404
    lambda c: put(c, f"/programs/{make_program(c)['id']}", {"name": "p", "source": "1"}, 9),  # 409 + revision
    lambda c: put(c, f"/programs/{make_program(c, name='q')['id']}", {"name": "p", "source": "1"}, None),  # 428
    lambda c: c.get("/api/v1/programs?limit=0"),                                     # 400 parameter
    lambda c: c.post("/api/v1/programs", data="x"),                                  # 415
    lambda c: c.delete("/api/v1/programs"),                                          # 405
])
def test_error_bodies_conform(client, make):
    r = make(client)
    assert r.status_code >= 400
    validate(r.get_json(), "Error")


def test_schema_rejects_what_it_should():
    with pytest.raises(jsonschema.ValidationError):
        validate({"program": {"id": "x"}}, "ProgramEnvelope")
    with pytest.raises(jsonschema.ValidationError):
        validate({"kind": "error", "category": "runtime"}, "Expected")


def test_auth_responses_conform(new_client):
    from conftest import API, GOOD_PASSWORD
    c = new_client()
    validate(c.get(f"{API}/auth/csrf").get_json(), "CsrfBootstrap")
    c.bootstrap()
    r = c.post(f"{API}/auth/register", json={"username": "conf1", "password": GOOD_PASSWORD})
    validate(r.get_json(), "RegisterAck")
    r = c.login("conf1")
    validate(r.get_json(), "LoginResponse")
    validate(c.get(f"{API}/auth/csrf").get_json(), "CsrfBootstrap")
    validate(c.get(f"{API}/auth/me").get_json(), "Me")
    r = c.put(f"{API}/auth/password", json={"current_password": GOOD_PASSWORD, "new_password": "another long passphrase 77"})
    validate(r.get_json(), "PasswordChanged")
    for resp in (c.post(f"{API}/auth/login", json={"username": "conf1", "password": "x"}, csrf=False),
                 new_client().get(f"{API}/auth/me")):
        validate(resp.get_json(), "Error")


def test_every_protected_operation_documents_401():
    for path, item in SPEC["paths"].items():
        if path.startswith("/auth/") and path in ("/auth/csrf", "/auth/register", "/auth/login") or path == "/health":
            continue
        for method, op in item.items():
            if method in ("get", "post", "put", "delete"):
                assert "401" in op["responses"], (path, method)
                if method != "get":
                    assert "403" in op["responses"], (path, method)
