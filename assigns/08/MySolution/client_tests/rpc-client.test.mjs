import test from "node:test";
import assert from "node:assert/strict";
import { createRpcClient, NetworkError, RpcFailure } from "../static/js/rpc-client.js";

function clientWith(handler) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init, body: JSON.parse(init.body) });
    return handler(calls[calls.length - 1]);
  };
  return { client: createRpcClient({ url: "/rpc", fetchImpl }), calls };
}
const reply = (body, status = 200) => ({ ok: status < 300, status, json: async () => body });
const okFor = (call, result) => reply({ jsonrpc: "2.0", id: call.body.id, result });

test("sends JSON-RPC 2.0 POST requests with the documented method names and params", async () => {
  const { client, calls } = clientWith((c) => okFor(c, {}));
  await client.health();
  await client.open(8);
  await client.next("abc", 5);
  await client.close("abc");
  assert.deepEqual(
    calls.map((c) => [c.body.method, c.body.params]),
    [
      ["service.health", {}],
      ["queens.open", { size: 8 }],
      ["queens.next", { stream_id: "abc", limit: 5 }],
      ["queens.close", { stream_id: "abc" }],
    ],
  );
  for (const c of calls) {
    assert.equal(c.url, "/rpc");
    assert.equal(c.init.method, "POST");
    assert.equal(c.init.headers["Content-Type"], "application/json");
    assert.equal(c.body.jsonrpc, "2.0");
  }
});

test("request ids are distinct and increasing", async () => {
  const { client, calls } = clientWith((c) => okFor(c, {}));
  await client.health();
  await client.health();
  await client.health();
  const ids = calls.map((c) => c.body.id);
  assert.deepEqual(ids, [...new Set(ids)].sort((a, b) => a - b));
  assert.equal(new Set(ids).size, 3);
});

test("returns the result member", async () => {
  const { client } = clientWith((c) => okFor(c, { events: [1], done: false }));
  assert.deepEqual(await client.next("x", 1), { events: [1], done: false });
});

test("a JSON-RPC error becomes RpcFailure with code, message and data", async () => {
  const { client } = clientWith((c) =>
    reply({ jsonrpc: "2.0", id: c.body.id, error: { code: -32020, message: "gone", data: { stream_id: "x" } } }));
  await assert.rejects(client.next("x", 1), (error) => {
    assert.ok(error instanceof RpcFailure);
    assert.equal(error.code, -32020);
    assert.equal(error.message, "gone");
    assert.deepEqual(error.data, { stream_id: "x" });
    return true;
  });
});

test("a rejected fetch becomes NetworkError", async () => {
  const client = createRpcClient({ fetchImpl: async () => { throw new TypeError("offline"); } });
  await assert.rejects(client.health(), (e) => e instanceof NetworkError && /reach the server/.test(e.message));
});

test("a non-2xx HTTP status becomes NetworkError naming the status", async () => {
  const { client } = clientWith(() => reply({ httpError: "x" }, 415));
  await assert.rejects(client.health(), (e) => e instanceof NetworkError && /415/.test(e.message));
});

test("an unparsable body becomes NetworkError", async () => {
  const { client } = clientWith(() => ({ ok: true, status: 200, json: async () => { throw new SyntaxError("bad"); } }));
  await assert.rejects(client.health(), (e) => e instanceof NetworkError && /not JSON/.test(e.message));
});

test("a response with the wrong id or version is rejected", async () => {
  const wrongId = clientWith((c) => reply({ jsonrpc: "2.0", id: c.body.id + 99, result: {} })).client;
  await assert.rejects(wrongId.health(), NetworkError);
  const wrongVersion = clientWith((c) => reply({ jsonrpc: "1.0", id: c.body.id, result: {} })).client;
  await assert.rejects(wrongVersion.health(), NetworkError);
  const empty = clientWith(() => reply(null)).client;
  await assert.rejects(empty.health(), NetworkError);
});
