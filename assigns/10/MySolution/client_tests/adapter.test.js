// Storage adapter: request shape, error mapping, pagination. Uses a fake fetch.

import test from "node:test";
import assert from "node:assert/strict";
import { createStorage, ApiError, NetworkError } from "../static/js/storage-adapter.js";

function fakeFetch(responses) {
  const calls = [];
  const impl = async (url, init) => {
    calls.push({ url, ...init });
    const next = responses.shift();
    if (next instanceof Error) throw next;
    const { status = 200, body, raw } = next;
    return {
      status,
      ok: status >= 200 && status < 300,
      json: async () => {
        if (raw !== undefined) throw new SyntaxError("bad json");
        return body;
      },
    };
  };
  return { impl, calls };
}

const storageWith = (responses) => {
  const f = fakeFetch(responses);
  return { storage: createStorage({ baseUrl: "/api/v1", fetchImpl: f.impl }), calls: f.calls };
};

test("update sends PUT with quoted If-Match and JSON body", async () => {
  const { storage, calls } = storageWith([{ body: { program: { id: "a", revision: 4 } } }]);
  const record = await storage.updateProgram("a", 3, { name: "n", source: "s", description: "" });
  assert.equal(record.revision, 4);
  assert.equal(calls[0].method, "PUT");
  assert.equal(calls[0].url, "/api/v1/programs/a");
  assert.equal(calls[0].headers["If-Match"], '"3"');
  assert.equal(calls[0].headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(calls[0].body), { name: "n", source: "s", description: "" });
});

test("reads send no If-Match and no body", async () => {
  const { storage, calls } = storageWith([{ body: { program: { id: "a" } } }]);
  await storage.getProgram("a");
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].headers["If-Match"], undefined);
  assert.equal(calls[0].body, undefined);
});

test("ids are URL-encoded", async () => {
  const { storage, calls } = storageWith([{ body: { program: {} } }]);
  await storage.getProgram("a/b c?");
  assert.equal(calls[0].url, "/api/v1/programs/a%2Fb%20c%3F");
});

test("delete returns nothing on 204 and sends If-Match", async () => {
  const { storage, calls } = storageWith([{ status: 204 }]);
  assert.equal(await storage.deleteProgram("a", 7), undefined);
  assert.equal(calls[0].headers["If-Match"], '"7"');
});

test("case mutations use the collection revision and return the collection", async () => {
  const col = { id: "c", revision: 3, cases: [] };
  const { storage, calls } = storageWith([
    { status: 201, body: { collection: col } },
    { body: { collection: col } },
    { body: { collection: col } },
  ]);
  const body = { name: "t", source: "1", expected: { kind: "value", value: "1" }, description: "" };
  assert.deepEqual(await storage.addCase("c", 2, body), col);
  await storage.updateCase("c", "t1", 3, body);
  await storage.deleteCase("c", "t1", 3);
  assert.deepEqual(calls.map((c) => [c.method, c.url, c.headers["If-Match"]]), [
    ["POST", "/api/v1/collections/c/cases", '"2"'],
    ["PUT", "/api/v1/collections/c/cases/t1", '"3"'],
    ["DELETE", "/api/v1/collections/c/cases/t1", '"3"'],
  ]);
});

test("listAll follows the cursor chain and encodes cursors", async () => {
  const { storage, calls } = storageWith([
    { body: { items: [{ id: 1 }, { id: 2 }], next_cursor: "a b" } },
    { body: { items: [{ id: 3 }], next_cursor: "c" } },
    { body: { items: [{ id: 4 }], next_cursor: null } },
  ]);
  const all = await storage.listPrograms();
  assert.deepEqual(all.map((x) => x.id), [1, 2, 3, 4]);
  assert.equal(calls[0].url, "/api/v1/programs?limit=100");
  assert.equal(calls[1].url, "/api/v1/programs?limit=100&cursor=a%20b");
  assert.equal(calls[2].url, "/api/v1/programs?limit=100&cursor=c");
});

test("error envelope becomes ApiError with code, field and current revision", async () => {
  const { storage } = storageWith([
    { status: 409, body: { error: { code: "revision_conflict", message: "stale", current_revision: 5 } } },
    { status: 400, body: { error: { code: "invalid_request", message: "bad name", field: "name" } } },
    { status: 404, body: { error: { code: "record_not_found", message: "gone" } } },
  ]);
  await assert.rejects(storage.getProgram("a"), (e) => {
    assert.ok(e instanceof ApiError);
    return e.isConflict && e.status === 409 && e.currentRevision === 5 && e.message === "stale";
  });
  await assert.rejects(storage.getProgram("a"), (e) => e.field === "name" && !e.isConflict);
  await assert.rejects(storage.getProgram("a"), (e) => e.isNotFound);
});

test("fetch failure becomes NetworkError", async () => {
  const { storage } = storageWith([new TypeError("fetch failed")]);
  await assert.rejects(storage.health(), (e) => e instanceof NetworkError && /Cannot reach/.test(e.message));
});

test("non-JSON reply becomes NetworkError, not a crash", async () => {
  const { storage } = storageWith([{ status: 502, raw: "<html>" }]);
  await assert.rejects(storage.health(), (e) => e instanceof NetworkError && /502/.test(e.message));
});

test("error reply without an envelope still yields ApiError", async () => {
  const { storage } = storageWith([{ status: 500, body: { oops: true } }]);
  await assert.rejects(storage.health(), (e) => e instanceof ApiError && e.status === 500);
});
