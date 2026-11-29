"""Small helpers that talk to the service only through the HTTP test client."""

API = "/api/v1"
JSON = {"Content-Type": "application/json"}


def etag(revision):
    return f'"{revision}"'


def post(client, path, body, **headers):
    return client.post(f"{API}{path}", json=body, headers=headers)


def put(client, path, body, revision, **headers):
    if revision is not None:
        headers["If-Match"] = etag(revision)
    return client.put(f"{API}{path}", json=body, headers=headers)


def delete(client, path, revision=None, **headers):
    if revision is not None:
        headers["If-Match"] = etag(revision)
    return client.delete(f"{API}{path}", headers=headers)


def get(client, path):
    return client.get(f"{API}{path}")


def make_program(client, name="p", source="1 + 2", **extra):
    r = post(client, "/programs", {"name": name, "source": source, **extra})
    assert r.status_code == 201, r.get_data(as_text=True)
    return r.get_json()["program"]


def make_collection(client, name="c", **extra):
    r = post(client, "/collections", {"name": name, **extra})
    assert r.status_code == 201, r.get_data(as_text=True)
    return r.get_json()["collection"]


VALUE_3 = {"kind": "value", "value": "3"}
SYNTAX = {"kind": "error", "category": "syntax"}
TYPE_ERR = {"kind": "error", "category": "type"}


def case_body(name="t", source="1 + 2", expected=VALUE_3, **extra):
    return {"name": name, "source": source, "expected": expected, **extra}


def add_case(client, collection, **kw):
    """Add a case using the collection's current revision; return the new collection."""
    r = post(
        client,
        f"/collections/{collection['id']}/cases",
        case_body(**kw),
        **{"If-Match": etag(collection["revision"])},
    )
    assert r.status_code == 201, r.get_data(as_text=True)
    return r.get_json()["collection"]


def error_of(response):
    body = response.get_json()
    assert list(body) == ["error"], body
    return body["error"]
