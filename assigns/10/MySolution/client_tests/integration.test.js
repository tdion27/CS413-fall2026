// Studio-level integration demonstration against a RUNNING service.
//
// Uses the real storage adapter, real RPC client and real studio controller
// against the real database service and the real LAMBDA3 service (no mocks).
// Needs STUDIO_URL, e.g. STUDIO_URL=http://127.0.0.1:8000. tests/test_client_integration.py
// starts a server and sets it; without it these tests are skipped.

import test from "node:test";
import { readdirSync, readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { createStorage } from "../static/js/storage-adapter.js";
import { createRpcClient } from "../static/js/rpc-client.js";
import { createStudio } from "../static/js/studio.js";
import { createAuth } from "../static/js/auth-adapter.js";
import { createBrowser } from "./browser.js";

const base = process.env.STUDIO_URL;
const skip = base ? false : "set STUDIO_URL to a running service";

// One account for the whole file; each studio is a separate "browser" (own
// cookie jar) that signs in through the real password and session API.
const USER = `it_${Math.random().toString(36).slice(2, 10)}`;
const PASSWORD = "integration test passphrase 2026";
let registered = false;

async function newStudio({ username = USER, password = PASSWORD, signIn = true } = {}) {
  const browser = createBrowser(base);
  const auth = createAuth({ baseUrl: "/api/v1", fetchImpl: browser.fetch });
  const storage = createStorage({ baseUrl: "/api/v1", fetchImpl: browser.fetch, auth });
  const rpc = createRpcClient({ url: `${base}/rpc` });
  await auth.init();
  if (!registered && username === USER) {
    await auth.register(USER, PASSWORD);
    registered = true;
  }
  if (signIn) await auth.login(username, password);
  const studio = createStudio({ storage, rpc, auth });
  studio.browser = browser;
  studio.auth = auth;
  return studio;
}

const FACTORIAL = `let
  fact : sint -> sint =
    fix fact(n: sint): sint =>
      if n <= 1 then 1 else n * fact(n - 1)
in
  fact(6)
end`;

async function addCase(studio, name, source, kind, value = "") {
  studio.editNewCase("name", name);
  studio.editNewCase("source", source);
  studio.editNewCase("expectedKind", kind);
  studio.editNewCase("expectedValue", value);
  await studio.addCase();
  assert.equal(studio.state.message.kind, "ok", studio.state.message.text);
}

test("save a program, then reload it in a 'later browser session'", { skip }, async () => {
  const session1 = await newStudio();
  await session1.checkServices();
  assert.equal(session1.state.service, "up");
  assert.equal(session1.state.lambda, "up");

  session1.newProgram();
  session1.editProgram("name", "factorial");
  session1.editProgram("description", "6!");
  session1.editProgram("source", FACTORIAL);
  await session1.saveProgram();
  assert.equal(session1.state.message.kind, "ok", session1.state.message.text);
  assert.equal(session1.state.program.revision, 1);
  const id = session1.state.program.id;

  await session1.checkProgram(); // the program really runs through LAMBDA3
  assert.equal(session1.state.check.outcome.value, "720");

  // edit and save again
  session1.editProgram("description", "6! (edited)");
  assert.ok(session1.isProgramDirty());
  await session1.saveProgram();
  assert.equal(session1.state.program.revision, 2);

  // a brand-new studio instance == a reloaded page, same running service
  const session2 = await newStudio();
  await session2.refreshPrograms();
  const listed = session2.state.programs.find((p) => p.id === id);
  assert.ok(listed, "saved program is listed");
  await session2.openProgram(id);
  assert.deepEqual(session2.state.program.draft, {
    name: "factorial", description: "6! (edited)", source: FACTORIAL,
  });
  assert.equal(session2.state.program.revision, 2);
  assert.ok(!session2.isProgramDirty());
});

test("stale revision across two sessions never overwrites silently", { skip }, async () => {
  const a = await newStudio();
  const b = await newStudio();
  a.newProgram(); a.editProgram("name", "shared"); a.editProgram("source", "1");
  await a.saveProgram();
  const id = a.state.program.id;
  await b.openProgram(id);

  a.editProgram("source", "2");
  await a.saveProgram(); // revision 2

  b.editProgram("source", "3");
  await b.saveProgram(); // stale: revision 1
  assert.ok(b.state.programConflict, "conflict shown");
  assert.equal(b.state.programConflict.serverCopy.source, "2");
  assert.equal(b.state.program.draft.source, "3", "my edit is still in the editor");

  const check = await newStudio();
  await check.openProgram(id);
  assert.equal(check.state.program.draft.source, "2", "server copy untouched");

  await b.reloadProgram();
  assert.equal(b.state.program.draft.source, "2");
  assert.equal(b.state.programConflict, null);
});

test("create a collection and run it through LAMBDA3: expected success and expected errors", { skip }, async () => {
  const studio = await newStudio();
  studio.state.newCollection.name = "integration demo";
  studio.state.newCollection.description = "value, syntax error, type error, one wrong expectation";
  await studio.createCollection();
  assert.equal(studio.state.message.kind, "ok", studio.state.message.text);

  await addCase(studio, "factorial 6", FACTORIAL, "value", "720");
  await addCase(studio, "syntax error", "if then", "syntax");
  await addCase(studio, "type error", "1 + true", "type");
  await addCase(studio, "wrong expectation", "6 * 7", "value", "41");
  await addCase(studio, "after the failure", "2 + 3", "value", "5");

  // reload the collection from the service in a second session
  const reloaded = await newStudio();
  await reloaded.openCollection(studio.state.collection.record.id);
  assert.deepEqual(reloaded.state.collection.record.cases.map((c) => c.name), [
    "factorial 6", "syntax error", "type error", "wrong expectation", "after the failure",
  ]);

  await reloaded.runCollection();
  const run = reloaded.state.run;
  assert.equal(run.state, "done");
  const byName = Object.fromEntries(run.results.map((r) => [r.name, r]));
  assert.equal(byName["factorial 6"].passed, true);
  assert.equal(byName["factorial 6"].outcome.value, "720");
  assert.equal(byName["syntax error"].passed, true);
  assert.equal(byName["syntax error"].outcome.category, "syntax");
  assert.equal(byName["type error"].passed, true);
  assert.equal(byName["type error"].outcome.category, "type");
  assert.equal(byName["wrong expectation"].passed, false);
  assert.equal(byName["wrong expectation"].outcome.value, "42");
  assert.equal(byName["after the failure"].passed, true, "run continued after a failure");
  assert.deepEqual(run.summary, { total: 5, passed: 4, failed: 1 });
  for (const r of run.results) {
    const stored = reloaded.state.collection.record.cases.find((c) => c.id === r.caseId);
    assert.equal(stored.source, r.source, "result tied to the case that produced it");
  }
  console.log("run summary:", run.results.map((r) => `${r.name}=${r.passed ? "PASS" : "FAIL"}`).join(", "));
});

test("case snapshots survive deleting the program they were copied from", { skip }, async () => {
  const studio = await newStudio();
  studio.newProgram(); studio.editProgram("name", "snapshot source"); studio.editProgram("source", "10 + 1");
  await studio.saveProgram();
  studio.state.newCollection.name = "snapshot collection";
  await studio.createCollection();
  studio.useProgramSourceForNewCase();
  studio.editNewCase("name", "from program");
  studio.editNewCase("expectedValue", "11");
  await studio.addCase();

  await studio.deleteProgram();
  assert.equal(studio.state.program, null);
  await studio.reloadCollection();
  assert.equal(studio.state.collection.record.cases[0].source, "10 + 1");
  await studio.runCollection();
  assert.deepEqual(studio.state.run.summary, { total: 1, passed: 1, failed: 0 });
});

test("timeouts and unexpected server errors are failures: never a pass, never an expected error",
  { skip, timeout: 60000 }, async () => {
    const studio = await newStudio();
    studio.state.newCollection.name = "failure demo";
    await studio.createCollection();
    const SLOW = "let fib : sint -> sint = fix fib(n: sint): sint => if n < 2 then n else fib(n - 1) + fib(n - 2) in fib(30) end";
    const RUNAWAY = "let f : sint -> sint = fix f(n: sint): sint => f(n) in f(0) end";
    await addCase(studio, "too slow", SLOW, "syntax");            // 5 s deadline -> timeout
    await addCase(studio, "runaway recursion", RUNAWAY, "type"); // unexpected server error
    await addCase(studio, "fine", "1 + 1", "value", "2");
    await studio.runCollection();
    const [slow, runaway, fine] = studio.state.run.results;
    assert.deepEqual([slow.outcome.kind, slow.outcome.reason, slow.passed], ["failure", "timeout", false]);
    assert.deepEqual([runaway.outcome.kind, runaway.outcome.reason, runaway.passed], ["failure", "server", false]);
    assert.equal(fine.passed, true, "the case after the failures still ran");
    assert.deepEqual(studio.state.run.summary, { total: 3, passed: 1, failed: 2 });
  });

// ---- password-authenticated flows (real server, real Argon2, real sessions) ----

async function freshAccount(prefix) {
  const username = `${prefix}_${Math.random().toString(36).slice(2, 8)}`;
  const password = `a long unique passphrase ${Math.random().toString(36).slice(2, 10)}`;
  const browser = createBrowser(base);
  const auth = createAuth({ baseUrl: "/api/v1", fetchImpl: browser.fetch });
  await auth.init();
  await auth.register(username, password);
  await auth.login(username, password);
  const storage = createStorage({ baseUrl: "/api/v1", fetchImpl: browser.fetch, auth });
  const studio = createStudio({ storage, rpc: createRpcClient({ url: `${base}/rpc` }), auth });
  return { username, password, browser, auth, storage, studio };
}

test("signed-out requests are rejected with 401 and the studio shows a sign-in prompt", { skip }, async () => {
  const browser = createBrowser(base);
  const auth = createAuth({ baseUrl: "/api/v1", fetchImpl: browser.fetch });
  assert.equal(await auth.init(), "signed_out");
  const storage = createStorage({ baseUrl: "/api/v1", fetchImpl: browser.fetch, auth });
  await assert.rejects(() => storage.listPrograms(), (e) => e.status === 401 && e.code === "authentication_required");
});

test("wrong password and unknown user give the same generic error", { skip }, async () => {
  const known = await freshAccount("known");
  const attempt = async (name, pw) => {
    const browser = createBrowser(base);
    const auth = createAuth({ baseUrl: "/api/v1", fetchImpl: browser.fetch });
    await auth.init();
    try { await auth.login(name, pw); } catch (e) { return [e.status, e.code, e.message]; }
    return null;
  };
  const a = await attempt(known.username, "this is definitely wrong 123");
  const b = await attempt("nobody_here_" + known.username, "this is definitely wrong 123");
  assert.deepEqual(a, b);
  assert.equal(a[0], 401);
});

test("one account cannot read another account's records over HTTP", { skip }, async () => {
  const alice = await freshAccount("alice");
  const bob = await freshAccount("bob");
  const p = await alice.storage.createProgram({ name: "secret", source: "1", description: "" });
  await assert.rejects(() => bob.storage.getProgram(p.id), (e) => e.status === 404);
  assert.deepEqual(await bob.storage.listPrograms(), []);
  assert.equal((await alice.storage.listPrograms()).length, 1);
});

test("unsaved edits survive a revoked session; the user signs in again and saves", { skip }, async () => {
  const me = await freshAccount("keep");
  me.studio.newProgram();
  me.studio.editProgram("name", "precious");
  me.studio.editProgram("source", "1 + 1");
  await me.studio.saveProgram();
  assert.equal(me.studio.state.program.revision, 1);
  me.studio.editProgram("source", "40 + 2"); // unsaved edit in the editor

  // Sign in from a second browser and change the password there: the server
  // revokes this browser's session.
  const other = createBrowser(base);
  const otherAuth = createAuth({ baseUrl: "/api/v1", fetchImpl: other.fetch });
  await otherAuth.init();
  await otherAuth.login(me.username, me.password);
  const newPassword = "the replacement passphrase 2027";
  await otherAuth.changePassword(me.password, newPassword);

  await me.studio.saveProgram(); // -> 401
  assert.ok(me.studio.state.authPrompt, "sign-in prompt shown");
  assert.equal(me.auth.state.status, "expired");
  assert.equal(me.studio.state.program.draft.source, "40 + 2", "edit still in the editor");
  assert.ok(me.studio.isProgramDirty());

  await me.studio.signInAgain(me.username, me.password); // old password: refused
  assert.ok(me.studio.state.authPrompt && me.studio.state.authPrompt.error, "error shown, prompt stays");
  assert.equal(me.studio.state.program.draft.source, "40 + 2");

  await me.studio.signInAgain(me.username, newPassword);
  assert.equal(me.studio.state.authPrompt, null);
  assert.equal(me.studio.state.program.draft.source, "40 + 2", "edit survived re-authentication");
  await me.studio.saveProgram();
  assert.equal(me.studio.state.message.kind, "ok", me.studio.state.message.text);
  assert.equal(me.studio.state.program.revision, 2);
  assert.equal(me.studio.state.program.saved.source, "40 + 2");
});

test("no session identifier or CSRF token reaches studio state or browser storage", { skip }, async () => {
  const me = await freshAccount("leak");
  await me.studio.refreshPrograms();
  const sessionValue = me.browser.jar.get("session");
  assert.ok(sessionValue && sessionValue.length >= 43);
  const dump = JSON.stringify({ studio: me.studio.state, auth: me.auth.state });
  assert.ok(!dump.includes(sessionValue), "session id never in state");
  assert.ok(!dump.includes(me.auth.csrfToken()), "csrf token is held in memory only, not in state");
  // ...and no studio source touches browser storage or document.cookie at all.
  const dir = new URL("../static/js/", import.meta.url);
  for (const name of readdirSync(dir)) {
    const code = readFileSync(new URL(name, dir), "utf8").replace(/\/\/.*$/gm, ""); // comments removed
    assert.doesNotMatch(code, /localStorage|sessionStorage|indexedDB|document\.cookie/, name);
  }
});

test("sign-out ends the server session", { skip }, async () => {
  const me = await freshAccount("bye");
  const stolen = createBrowser(base);
  for (const [k, v] of me.browser.jar) stolen.jar.set(k, v);
  await me.studio.signOut();
  assert.equal(me.auth.state.status, "signed_out");
  const r = await stolen.fetch("/api/v1/auth/me");
  assert.equal(r.status, 401);
});
