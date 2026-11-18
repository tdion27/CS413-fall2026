"""Shared helpers for HTTP-level tests."""

import json


def request(method, params=..., id=1):
    body = {"jsonrpc": "2.0", "method": method, "id": id}
    if params is not ...:
        body["params"] = params
    return body


def post_raw(client, data, content_type="application/json"):
    response = client.post("/rpc", data=data, content_type=content_type)
    body = response.get_data()
    return response.status_code, (json.loads(body) if body else None), response


def post(client, payload):
    return post_raw(client, json.dumps(payload).encode())


def rpc(client, method, params=..., id=1):
    status, body, _ = post(client, request(method, params, id))
    return status, body


def ok(client, method, params, id=1):
    status, body = rpc(client, method, params, id)
    assert status == 200, body
    assert "error" not in body, body
    assert body["jsonrpc"] == "2.0" and body["id"] == id
    return body["result"]


def err(client, method, params, code, id=1):
    status, body = rpc(client, method, params, id)
    assert status == 200
    assert "result" not in body and body["jsonrpc"] == "2.0" and body["id"] == id
    assert body["error"]["code"] == code, body
    return body["error"]
