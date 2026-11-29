// Test doubles for the controller tests: an in-memory storage that behaves
// like the real adapter (revisions, conflicts, not-found) and a scriptable
// LAMBDA3 stand-in. These are used ONLY by unit tests of the controller; the
// integration test uses the real services.

import { ApiError, NetworkError } from "../static/js/storage-adapter.js";
import { RpcFailure, SYNTAX_ERROR, TYPE_ERROR } from "../static/js/rpc-client.js";

const api = (status, code, message, extra = {}) =>
  new ApiError({ status, code, message, ...extra });

export function fakeStorage() {
  let n = 0;
  const programs = new Map();
  const collections = new Map();
  const fake = {
    down: false,          // simulate an unreachable service
    calls: [],
    programs, collections,
  };
  const guard = (name) => {
    fake.calls.push(name);
    if (fake.down) throw new NetworkError("Cannot reach the database service");
  };
  const need = (map, id, label) => {
    if (!map.has(id)) throw api(404, "record_not_found", `No ${label}`);
    return map.get(id);
  };
  const checkRev = (rec, revision) => {
    if (rec.revision !== revision) {
      throw api(409, "revision_conflict", "stale", { current_revision: rec.revision });
    }
  };
  const dup = (map, name, ownId) => {
    for (const r of map.values()) if (r.name === name.trim() && r.id !== ownId) throw api(409, "duplicate_name", "duplicate", { field: "name" });
  };
  const copy = (x) => structuredClone(x);

  Object.assign(fake, {
    health: async () => { guard("health"); return { status: "ok" }; },
    listPrograms: async () => { guard("listPrograms"); return [...programs.values()].map(copy); },
    getProgram: async (id) => { guard("getProgram"); return copy(need(programs, id, "program")); },
    createProgram: async (f) => {
      guard("createProgram");
      if (!f.name.trim()) throw api(400, "invalid_request", "name must not be blank", { field: "name" });
      dup(programs, f.name);
      const rec = { id: `p${++n}`, ...f, name: f.name.trim(), revision: 1 };
      programs.set(rec.id, rec);
      return copy(rec);
    },
    updateProgram: async (id, revision, f) => {
      guard("updateProgram");
      const rec = need(programs, id, "program");
      checkRev(rec, revision);
      dup(programs, f.name, id);
      Object.assign(rec, f, { name: f.name.trim(), revision: rec.revision + 1 });
      return copy(rec);
    },
    deleteProgram: async (id, revision) => {
      guard("deleteProgram");
      checkRev(need(programs, id, "program"), revision);
      programs.delete(id);
    },
    listCollections: async () => { guard("listCollections"); return [...collections.values()].map(copy); },
    getCollection: async (id) => { guard("getCollection"); return copy(need(collections, id, "collection")); },
    createCollection: async (f) => {
      guard("createCollection");
      dup(collections, f.name);
      const rec = { id: `c${++n}`, ...f, name: f.name.trim(), revision: 1, cases: [] };
      collections.set(rec.id, rec);
      return copy(rec);
    },
    updateCollection: async (id, revision, f) => {
      guard("updateCollection");
      const rec = need(collections, id, "collection");
      checkRev(rec, revision);
      Object.assign(rec, f, { revision: rec.revision + 1 });
      return copy(rec);
    },
    deleteCollection: async (id, revision) => {
      guard("deleteCollection");
      checkRev(need(collections, id, "collection"), revision);
      collections.delete(id);
    },
    addCase: async (cid, revision, f) => {
      guard("addCase");
      const rec = need(collections, cid, "collection");
      checkRev(rec, revision);
      if (rec.cases.some((c) => c.name === f.name.trim())) throw api(409, "duplicate_name", "dup", { field: "name" });
      rec.cases.push({ id: `t${++n}`, ...f, name: f.name.trim() });
      rec.revision += 1;
      return copy(rec);
    },
    updateCase: async (cid, tid, revision, f) => {
      guard("updateCase");
      const rec = need(collections, cid, "collection");
      const i = rec.cases.findIndex((c) => c.id === tid);
      if (i < 0) throw api(404, "record_not_found", "no case");
      checkRev(rec, revision);
      rec.cases[i] = { id: tid, ...f, name: f.name.trim() };
      rec.revision += 1;
      return copy(rec);
    },
    deleteCase: async (cid, tid, revision) => {
      guard("deleteCase");
      const rec = need(collections, cid, "collection");
      const i = rec.cases.findIndex((c) => c.id === tid);
      if (i < 0) throw api(404, "record_not_found", "no case");
      checkRev(rec, revision);
      rec.cases.splice(i, 1);
      rec.revision += 1;
      return copy(rec);
    },
  });
  return fake;
}

// LAMBDA3 stand-in for CONTROLLER unit tests only: "N" -> value N,
// "syntax" -> syntax error, "type" -> type error.
export function fakeRpc() {
  const rpc = {
    calls: [],
    gate: null, // optional promise a test can hold open to pause a run
    health: async () => ({ status: "ok" }),
    interpret: async (source) => {
      rpc.calls.push(source);
      if (rpc.gate) await rpc.gate;
      if (source === "syntax") throw new RpcFailure({ code: SYNTAX_ERROR, message: "syntax" });
      if (source === "type") throw new RpcFailure({ code: TYPE_ERROR, message: "type" });
      return { type: "sint", value: source };
    },
  };
  return rpc;
}
