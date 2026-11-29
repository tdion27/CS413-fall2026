// Studio-level integration demonstration against a RUNNING service.
//
// Uses the real storage adapter, real RPC client and real studio controller
// against the real database service and the real LAMBDA3 service (no mocks).
// Needs STUDIO_URL, e.g. STUDIO_URL=http://127.0.0.1:8000. tests/test_client_integration.py
// starts a server and sets it; without it these tests are skipped.

import test from "node:test";
import assert from "node:assert/strict";
import { createStorage } from "../static/js/storage-adapter.js";
import { createRpcClient } from "../static/js/rpc-client.js";
import { createStudio } from "../static/js/studio.js";

const base = process.env.STUDIO_URL;
const skip = base ? false : "set STUDIO_URL to a running service";

const newStudio = () =>
  createStudio({
    storage: createStorage({ baseUrl: `${base}/api/v1` }),
    rpc: createRpcClient({ url: `${base}/rpc` }),
  });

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
  const session1 = newStudio();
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
  const session2 = newStudio();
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
  const a = newStudio();
  const b = newStudio();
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

  const check = newStudio();
  await check.openProgram(id);
  assert.equal(check.state.program.draft.source, "2", "server copy untouched");

  await b.reloadProgram();
  assert.equal(b.state.program.draft.source, "2");
  assert.equal(b.state.programConflict, null);
});

test("create a collection and run it through LAMBDA3: expected success and expected errors", { skip }, async () => {
  const studio = newStudio();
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
  const reloaded = newStudio();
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
  const studio = newStudio();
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
    const studio = newStudio();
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
