// Authentication adapter, CSRF handling in the storage adapter, and the
// controller's behaviour when the session ends. Uses scripted fetch
// functions and fake services: UNIT tests only (the real server is exercised
// by integration.test.js).

import test from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";
import { createAuth } from "../static/js/auth-adapter.js";
import { createStorage, ApiError } from "../static/js/storage-adapter.js";
import { createStudio } from "../static/js/studio.js";
import { fakeStorage, fakeRpc } from "./fakes.js";

const dom = new JSDOM('<!doctype html><div id="app"></div>', { pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
const { mountUi } = await import("../static/js/ui.js");

const reply = (status, body, headers = {}) => ({
  status, ok: status >= 200 && status < 300,
  headers: { get: (k) => headers[k] ?? null },
  json: async () => body,
});
const envelope = (status, code, message = code) => reply(status, { error: { code, message } });

function scripted(handler) {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, ...options });
    return handler(url, options, calls);
  };
  fetchImpl.calls = calls;
  return fetchImpl;
}

// ---- auth adapter ---------------------------------------------------------

test("init: anonymous bootstrap reads the CSRF token and reports signed out", async () => {
  const f = scripted(() => reply(200, { csrf_token: "anon-1", authenticated: false }));
  const auth = createAuth({ fetchImpl: f });
  assert.equal(await auth.init(), "signed_out");
  assert.equal(auth.csrfToken(), "anon-1");
  assert.equal(f.calls[0].credentials, "same-origin");
});

test("init: a live session is recognised and the user loaded", async () => {
  const f = scripted((url) => url.endsWith("/auth/csrf")
    ? reply(200, { csrf_token: "s-1", authenticated: true })
    : reply(200, { user: { id: "u_1", username: "ann" } }));
  const auth = createAuth({ fetchImpl: f });
  assert.equal(await auth.init(), "signed_in");
  assert.deepEqual(auth.state.user, { id: "u_1", username: "ann" });
});

test("login sends the anonymous token, then keeps the new session-bound token", async () => {
  const f = scripted((url) => {
    if (url.endsWith("/auth/csrf")) return reply(200, { csrf_token: "anon-1", authenticated: false });
    return reply(200, { user: { id: "u_1", username: "ann" }, csrf_token: "sess-9" });
  });
  const auth = createAuth({ fetchImpl: f });
  await auth.init();
  await auth.login("ann", "pw");
  assert.equal(f.calls[1].headers["X-CSRF-Token"], "anon-1");
  assert.equal(f.calls[1].method, "POST");
  assert.equal(auth.csrfToken(), "sess-9");
  assert.equal(auth.state.status, "signed_in");
});

test("a failed login surfaces the generic error and stays signed out", async () => {
  const f = scripted((url) => url.endsWith("/auth/csrf")
    ? reply(200, { csrf_token: "a", authenticated: false })
    : envelope(401, "invalid_credentials", "Username or password is incorrect."));
  const auth = createAuth({ fetchImpl: f });
  await auth.init();
  await assert.rejects(() => auth.login("x", "y"), (e) => e instanceof ApiError && e.status === 401);
  assert.equal(auth.state.status, "signed_out");
});

test("rate limiting exposes Retry-After to the UI", async () => {
  const f = scripted((url) => url.endsWith("/auth/csrf")
    ? reply(200, { csrf_token: "a", authenticated: false })
    : reply(429, { error: { code: "rate_limited", message: "Too many attempts." } }, { "Retry-After": "30" }));
  const auth = createAuth({ fetchImpl: f });
  await auth.init();
  await assert.rejects(() => auth.login("x", "y"), (e) => e.code === "rate_limited" && e.retryAfter === 30);
});

test("password change replaces the CSRF token", async () => {
  const f = scripted(() => reply(200, { csrf_token: "fresh" }));
  const auth = createAuth({ fetchImpl: f });
  await auth.changePassword("old", "new");
  assert.equal(f.calls[0].headers["Content-Type"], "application/json");
  assert.equal(auth.csrfToken(), "fresh");
});

test("logout clears the token and status even if the request fails", async () => {
  const f = scripted((url) => url.endsWith("/auth/csrf")
    ? reply(200, { csrf_token: "s", authenticated: false })
    : envelope(500, "internal_error"));
  const auth = createAuth({ fetchImpl: f });
  await auth.init();
  await assert.rejects(() => auth.logout());
  assert.equal(auth.csrfToken(), null);
  assert.equal(auth.state.status, "signed_out");
});

// ---- storage adapter + auth ------------------------------------------------

function authStub(token = "tok") {
  const stub = { token, refreshed: 0, rejected: 0,
    csrfToken: () => stub.token,
    refreshCsrf: async () => { stub.refreshed += 1; stub.token = "tok-2"; },
    sessionRejected: () => { stub.rejected += 1; } };
  return stub;
}

test("the storage adapter adds the CSRF header to writes only and never builds credentials", async () => {
  const a = authStub();
  const f = scripted(() => reply(200, { program: { id: "p", revision: 1 }, items: [], next_cursor: null }));
  const storage = createStorage({ fetchImpl: f, auth: a });
  await storage.listPrograms();
  await storage.createProgram({ name: "n", source: "1", description: "" });
  assert.equal(f.calls[0].headers["X-CSRF-Token"], undefined, "reads carry no token");
  assert.equal(f.calls[1].headers["X-CSRF-Token"], "tok");
  for (const c of f.calls) {
    assert.equal(c.credentials, "same-origin");
    assert.ok(!("Authorization" in c.headers) && !("Cookie" in c.headers));
  }
});

test("a stale CSRF token is refreshed once and the write retried", async () => {
  const a = authStub();
  const f = scripted((url, o, calls) => calls.length === 1
    ? envelope(403, "csrf_failed")
    : reply(201, { program: { id: "p", revision: 1 } }));
  const storage = createStorage({ fetchImpl: f, auth: a });
  const p = await storage.createProgram({ name: "n", source: "1", description: "" });
  assert.equal(p.id, "p");
  assert.equal(a.refreshed, 1);
  assert.equal(f.calls[1].headers["X-CSRF-Token"], "tok-2");
});

test("a persistent CSRF failure is reported, not retried forever", async () => {
  const a = authStub();
  const f = scripted(() => envelope(403, "csrf_failed"));
  const storage = createStorage({ fetchImpl: f, auth: a });
  await assert.rejects(() => storage.createProgram({ name: "n", source: "1", description: "" }), (e) => e.status === 403);
  assert.equal(f.calls.length, 2);
});

test("a 401 tells the auth adapter the session ended", async () => {
  const a = authStub();
  const storage = createStorage({ fetchImpl: scripted(() => envelope(401, "authentication_required")), auth: a });
  await assert.rejects(() => storage.listPrograms(), (e) => e.status === 401);
  assert.equal(a.rejected, 1);
});

test("auth adapter: 401 from storage marks the session expired", async () => {
  const f = scripted((url) => url.endsWith("/auth/csrf")
    ? reply(200, { csrf_token: "s", authenticated: true })
    : reply(200, { user: { id: "u_1", username: "ann" } }));
  const auth = createAuth({ fetchImpl: f });
  await auth.init();
  auth.sessionRejected();
  assert.equal(auth.state.status, "expired");
  assert.equal(auth.csrfToken(), null);
});

// ---- controller: the session ends while the user has unsaved work ---------

function fakeAuth(userId = "u_1") {
  const a = {
    state: { status: "signed_in", user: { id: userId, username: "ann" } },
    nextUser: { id: userId, username: "ann" }, failWith: null, loggedOut: 0,
    login: async () => {
      if (a.failWith) throw a.failWith;
      a.state.user = a.nextUser; a.state.status = "signed_in"; return a.nextUser;
    },
    logout: async () => { a.loggedOut += 1; a.state.status = "signed_out"; },
    changePassword: async () => {},
  };
  return a;
}

function expiredSetup() {
  const storage = fakeStorage();
  const auth = fakeAuth();
  const studio = createStudio({ storage, rpc: fakeRpc(), auth });
  const expire = () => {
    for (const name of ["createProgram", "updateProgram", "listPrograms", "addCase"]) {
      storage[name] = async () => { throw new ApiError({ status: 401, code: "authentication_required", message: "Sign in to continue." }); };
    }
  };
  return { storage, auth, studio, expire };
}

test("401 keeps every unsaved edit and opens the sign-in prompt", async () => {
  const { studio, expire } = expiredSetup();
  studio.newProgram();
  studio.editProgram("name", "draft");
  studio.editProgram("source", "1 + 2");
  expire();
  await studio.saveProgram();
  assert.ok(studio.state.authPrompt);
  assert.equal(studio.state.message.kind, "error");
  assert.match(studio.state.message.text, /unsaved edits are still here/);
  assert.deepEqual(studio.state.program.draft, { name: "draft", source: "1 + 2", description: "" });
  assert.ok(studio.isProgramDirty());
});

test("signing in again as the same user keeps the drafts; saving then works", async () => {
  const { storage, studio, expire } = expiredSetup();
  studio.newProgram(); studio.editProgram("name", "draft"); studio.editProgram("source", "7");
  const realCreate = storage.createProgram;
  expire();
  await studio.saveProgram();
  storage.createProgram = realCreate; storage.updateProgram = fakeStorage().updateProgram; storage.listPrograms = async () => [];
  await studio.signInAgain("ann", "pw");
  assert.equal(studio.state.authPrompt, null);
  assert.equal(studio.state.program.draft.source, "7");
  assert.match(studio.state.message.text, /kept/);
  await studio.saveProgram();
  assert.equal(studio.state.program.revision, 1);
});

test("a failed re-sign-in shows the error and keeps the prompt and the drafts", async () => {
  const { auth, studio, expire } = expiredSetup();
  studio.newProgram(); studio.editProgram("name", "draft"); studio.editProgram("source", "7");
  expire();
  await studio.saveProgram();
  auth.failWith = new ApiError({ status: 401, code: "invalid_credentials", message: "Username or password is incorrect." });
  await studio.signInAgain("ann", "wrong");
  assert.equal(studio.state.authPrompt.error, "Username or password is incorrect.");
  assert.equal(studio.state.program.draft.source, "7");
});

test("signing in as a different account never carries saved records across", async () => {
  const { auth, storage, studio, expire } = expiredSetup();
  studio.newProgram(); studio.editProgram("name", "mine"); studio.editProgram("source", "1");
  await studio.saveProgram();
  studio.editProgram("source", "2");
  expire();
  await studio.saveProgram();
  auth.nextUser = { id: "u_2", username: "bob" };
  storage.listPrograms = async () => []; storage.listCollections = async () => [];
  await studio.signInAgain("bob", "pw");
  assert.equal(studio.state.program.id, null, "treated as a new, unsaved program");
  assert.equal(studio.state.program.draft.source, "2", "the text is not lost");
  assert.match(studio.state.message.text, /different account/);
  assert.equal(studio.state.user.username, "bob");
});

test("sign-out drops account data from memory", async () => {
  const { auth, studio } = expiredSetup();
  studio.newProgram(); studio.editProgram("name", "x"); studio.editProgram("source", "1");
  await studio.saveProgram();
  await studio.signOut();
  assert.equal(auth.loggedOut, 1);
  assert.equal(studio.state.program, null);
  assert.deepEqual(studio.state.programs, []);
  assert.equal(studio.state.user, null);
});

// ---- UI --------------------------------------------------------------------

const q = (sel) => document.querySelector(sel);
const tick = () => new Promise((r) => setTimeout(r, 0));

test("UI: the session-expired dialog sits over the editor, which keeps its text", async () => {
  document.getElementById("app").replaceChildren();
  const { studio, expire } = expiredSetup();
  mountUi(document.getElementById("app"), studio, { confirmFn: () => true });
  studio.newProgram(); studio.editProgram("name", "draft"); studio.editProgram("source", "keep me");
  expire();
  await studio.saveProgram();
  await tick();
  const dialog = q('[role="dialog"]');
  assert.ok(dialog, "dialog shown");
  assert.match(dialog.textContent, /unsaved edits are kept/);
  assert.equal(q('[data-key="prog-source"]').value, "keep me");
  assert.equal(q('[data-key="again-pass"]').type, "password");
  assert.equal(q('[data-key="again-pass"]').autocomplete, "current-password");
  assert.equal(q('[data-testid="username"]').textContent, "ann");
});
