"""Health, content types, routes, methods, malformed bodies, error envelope."""

import json

import pytest

from helpers import API, error_of, etag, make_program, post


def test_health(client):
    r = client.get(f"{API}/health")
    assert r.status_code == 200
    assert r.mimetype == "application/json"
    assert r.get_json() == {"status": "ok", "version": "2.0"}


def test_unknown_route_is_404_json(client):
    r = client.get(f"{API}/nothing")
    assert r.status_code == 404
    assert r.mimetype == "application/json"
    assert error_of(r)["code"] == "record_not_found"


def test_unversioned_route_is_404(client):
    assert client.get("/programs").status_code == 404


@pytest.mark.parametrize(
    "method,path,allowed",
    [
        ("post", "/health", "GET"),
        ("delete", "/programs", "GET, POST"),
        ("patch", "/programs/x", "DELETE, GET, PUT"),
        ("put", "/collections", "GET, POST"),
        ("get", "/collections/x/cases", "POST"),
        ("patch", "/collections/x/cases/y", "DELETE, PUT"),
    ],
)
def test_known_route_wrong_method_is_405(client, method, path, allowed):
    r = getattr(client, method)(f"{API}{path}")
    assert r.status_code == 405
    assert r.mimetype == "application/json"
    assert error_of(r)["code"] == "method_not_allowed"
    assert set(r.headers["Allow"].split(", ")) >= set(allowed.split(", "))


def test_post_without_json_content_type_is_415(client):
    r = client.post(f"{API}/programs", data='{"name":"a","source":"1"}')
    assert r.status_code == 415
    assert r.mimetype == "application/json"
    assert error_of(r)["code"] == "invalid_request"


def test_post_with_wrong_content_type_is_415(client):
    r = client.post(
        f"{API}/programs",
        data='{"name":"a","source":"1"}',
        headers={"Content-Type": "text/plain"},
    )
    assert r.status_code == 415


def test_put_with_wrong_content_type_is_415(client):
    p = make_program(client)
    r = client.put(
        f"{API}/programs/{p['id']}",
        data="x",
        headers={"Content-Type": "text/plain", "If-Match": etag(1)},
    )
    assert r.status_code == 415


def test_charset_parameter_is_accepted(client):
    r = client.post(
        f"{API}/programs",
        data=json.dumps({"name": "a", "source": "1"}),
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    assert r.status_code == 201


@pytest.mark.parametrize("raw", [b"{", b"", b"not json", b'{"name": }', b"\xff\xfe"])
def test_malformed_json_is_400(client, raw):
    r = client.post(
        f"{API}/programs", data=raw, headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 400
    assert error_of(r)["code"] == "invalid_request"


@pytest.mark.parametrize("raw", [b"NaN", b'{"name":"a","source":Infinity}'])
def test_nonstandard_json_constants_are_400(client, raw):
    r = client.post(
        f"{API}/programs", data=raw, headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 400


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"5", b"null", b"true"])
def test_non_object_json_body_is_400(client, raw):
    r = client.post(
        f"{API}/programs", data=raw, headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 400
    assert error_of(r)["code"] == "invalid_request"


def test_oversized_body_is_413_json(client):
    big = json.dumps({"name": "a", "source": "x" * (1024 * 1024 + 10)})
    r = client.post(
        f"{API}/programs", data=big, headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 413
    assert r.mimetype == "application/json"
    assert error_of(r)["code"] == "invalid_request"


def test_oversized_body_checked_before_content_type(client):
    r = client.post(
        f"{API}/programs",
        data="x" * (1024 * 1024 + 10),
        headers={"Content-Type": "text/plain"},
    )
    assert r.status_code == 413


def test_error_envelope_shape(client):
    r = post(client, "/programs", {"name": "a"})
    assert r.status_code == 400
    err = error_of(r)
    assert set(err) <= {"code", "message", "field", "current_revision"}
    assert isinstance(err["message"], str) and err["field"] == "source"
    assert "current_revision" not in err


def test_unexpected_failure_is_500_without_details(app, client):
    service = app.extensions["studio_service"]

    def boom(*_a, **_k):
        raise RuntimeError("secret internal detail /etc/passwd")

    service.get_program = boom
    r = client.get(f"{API}/programs/x")
    assert r.status_code == 500
    assert r.mimetype == "application/json"
    err = error_of(r)
    assert err["code"] == "internal_error"
    assert "secret" not in r.get_data(as_text=True)
