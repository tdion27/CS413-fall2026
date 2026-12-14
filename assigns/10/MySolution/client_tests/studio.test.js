// Studio controller: workflows, dirty tracking, conflicts, run labelling.

import test from "node:test";
import assert from "node:assert/strict";
import { createStudio } from "../static/js/studio.js";
import { fakeStorage, fakeRpc } from "./fakes.js";

function setup() {
  const storage = fakeStorage();
  const rpc = fakeRpc();
  const studio = createStudio({ storage, rpc });
  return { storage, rpc, studio, state: studio.state };
}

async function savedProgram(ctx, name = "prog", source = "1") {
  ctx.studio.newProgram();
  ctx.studio.editProgram("name", name);
  ctx.studio.editProgram("source", source);
  await ctx.studio.saveProgram();
  return ctx.state.program.id;
}

async function collectionWithCases(ctx, specs) {
  ctx.state.newCollection.name = "coll";
  await ctx.studio.createCollection();
  for (const [name, source, kind = "value", value = source] of specs) {
    ctx.studio.editNewCase("name", name);
    ctx.studio.editNewCase("source", source);
    ctx.studio.editNewCase("expectedKind", kind);
    ctx.studio.editNewCase("expectedValue", value);
    await ctx.studio.addCase();
  }
}

// ---- programs -----------------------------------------------------------

test("a new empty program is clean; typing makes it dirty; saving makes it clean", async () => {
  const c = setup();
  c.studio.newProgram();
  assert.equal(c.studio.isProgramDirty(), false);
  c.studio.editProgram("name", "p");
  assert.equal(c.studio.isProgramDirty(), true);
  c.studio.editProgram("source", "1");
  await c.studio.saveProgram();
  assert.equal(c.studio.isProgramDirty(), false);
  assert.equal(c.state.program.revision, 1);
  assert.equal(c.state.programs.length, 1);
  assert.match(c.state.message.text, /Saved \(revision 1\)/);
});

test("editing back to the saved text is not dirty", async () => {
  const c = setup();
  await savedProgram(c, "p", "abc");
  c.studio.editProgram("source", "abcd");
  assert.ok(c.studio.isProgramDirty());
  c.studio.editProgram("source", "abc");
  assert.ok(!c.studio.isProgramDirty());
});

test("save, then open in a fresh studio (new browser session) returns the same program", async () => {
  const c = setup();
  const id = await savedProgram(c, "persisted", "6 * 7");
  const second = createStudio({ storage: c.storage, rpc: c.rpc });
  await second.refreshPrograms();
  assert.deepEqual(second.state.programs.map((p) => p.name), ["persisted"]);
  await second.openProgram(id);
  assert.deepEqual(second.state.program.draft, { name: "persisted", source: "6 * 7", description: "" });
});

test("validation feedback keeps the draft and names the field", async () => {
  const c = setup();
  c.studio.newProgram();
  c.studio.editProgram("source", "1"); // name stays blank
  await c.studio.saveProgram();
  assert.equal(c.state.message.kind, "error");
  assert.equal(c.state.message.field, "name");
  assert.ok(c.studio.isProgramDirty());
  assert.equal(c.state.program.id, null);
  c.studio.editProgram("name", "now valid");
  assert.equal(c.state.message, null); // the field error clears when the field is edited
});

test("a stale save shows a conflict, keeps my edits and does not overwrite the server", async () => {
  const c = setup();
  const id = await savedProgram(c, "p", "mine-v1");
  await c.storage.updateProgram(id, 1, { name: "p", source: "theirs", description: "" });
  c.studio.editProgram("source", "mine-v2");
  await c.studio.saveProgram();
  assert.equal(c.state.programConflict.serverCopy.revision, 2);
  assert.equal(c.state.program.draft.source, "mine-v2");
  assert.equal(c.storage.programs.get(id).source, "theirs");
  assert.equal(c.storage.programs.get(id).revision, 2);
  assert.ok(c.studio.isProgramDirty());
});

test("reloading the server copy replaces the draft and clears the conflict", async () => {
  const c = setup();
  const id = await savedProgram(c, "p", "mine");
  await c.storage.updateProgram(id, 1, { name: "p", source: "theirs", description: "" });
  c.studio.editProgram("source", "mine-2");
  await c.studio.saveProgram();
  await c.studio.reloadProgram();
  assert.equal(c.state.programConflict, null);
  assert.equal(c.state.program.draft.source, "theirs");
  assert.equal(c.state.program.revision, 2);
  assert.ok(!c.studio.isProgramDirty());
});

test("explicit overwrite saves my text on top of the newer revision", async () => {
  const c = setup();
  const id = await savedProgram(c, "p", "v1");
  await c.storage.updateProgram(id, 1, { name: "p", source: "theirs", description: "" });
  c.studio.editProgram("source", "mine");
  await c.studio.saveProgram();
  await c.studio.overwriteWithMine();
  assert.equal(c.storage.programs.get(id).source, "mine");
  assert.equal(c.storage.programs.get(id).revision, 3);
  assert.equal(c.state.programConflict, null);
});

test("saving a program deleted elsewhere reports it, and 'overwrite' re-creates it", async () => {
  const c = setup();
  const id = await savedProgram(c, "p", "v1");
  c.storage.programs.delete(id);
  c.studio.editProgram("source", "v2");
  await c.studio.saveProgram();
  assert.equal(c.state.programConflict.serverCopy, null);
  await c.studio.overwriteWithMine();
  assert.equal(c.storage.programs.size, 1);
  assert.equal([...c.storage.programs.values()][0].source, "v2");
  assert.equal(c.state.program.revision, 1);
});

test("closing a conflict on a deleted program discards the editor", async () => {
  const c = setup();
  const id = await savedProgram(c);
  c.storage.programs.delete(id);
  c.studio.editProgram("source", "x");
  await c.studio.saveProgram();
  await c.studio.reloadProgram();
  assert.equal(c.state.program, null);
  assert.equal(c.state.programConflict, null);
});

test("a network error keeps the unsaved edits and marks the service down", async () => {
  const c = setup();
  const id = await savedProgram(c, "p", "v1");
  c.storage.down = true;
  c.studio.editProgram("source", "v2");
  await c.studio.saveProgram();
  assert.equal(c.state.service, "down");
  assert.match(c.state.message.text, /unsaved edits are still here/);
  assert.equal(c.state.program.draft.source, "v2");
  assert.ok(c.studio.isProgramDirty());
  c.storage.down = false;
  await c.studio.saveProgram();
  assert.equal(c.state.service, "up");
  assert.equal(c.storage.programs.get(id).source, "v2");
});

test("deleting a program removes it; a stale delete is a conflict", async () => {
  const c = setup();
  const id = await savedProgram(c);
  await c.storage.updateProgram(id, 1, { name: "prog", source: "z", description: "" });
  await c.studio.deleteProgram();
  assert.ok(c.state.programConflict);
  assert.ok(c.storage.programs.has(id));
  await c.studio.reloadProgram();
  await c.studio.deleteProgram();
  assert.equal(c.storage.programs.size, 0);
  assert.equal(c.state.program, null);
  assert.equal(c.state.programs.length, 0);
});

test("running the open program uses the current (even unsaved) text", async () => {
  const c = setup();
  await savedProgram(c, "p", "5");
  c.studio.editProgram("source", "7");
  await c.studio.checkProgram();
  assert.deepEqual(c.rpc.calls, ["7"]);
  assert.equal(c.state.check.outcome.value, "7");
  c.studio.editProgram("source", "syntax");
  await c.studio.checkProgram();
  assert.equal(c.state.check.outcome.category, "syntax");
});

// ---- collections and cases ------------------------------------------------

test("create a collection, add cases, edit one in place, delete one", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"], ["b", "2"], ["c", "3"]]);
  const rec = () => c.state.collection.record;
  assert.deepEqual(rec().cases.map((x) => x.name), ["a", "b", "c"]);
  assert.equal(rec().revision, 4);
  const bId = rec().cases[1].id;
  c.studio.editCase(bId, "name", "B2");
  c.studio.editCase(bId, "expectedKind", "type");
  assert.deepEqual(c.studio.dirtyCaseIds(), [bId]);
  await c.studio.saveCase(bId);
  assert.deepEqual(rec().cases.map((x) => x.name), ["a", "B2", "c"]);
  assert.deepEqual(rec().cases[1].expected, { kind: "error", category: "type" });
  assert.deepEqual(c.studio.dirtyCaseIds(), []);
  await c.studio.deleteCase(bId);
  assert.deepEqual(rec().cases.map((x) => x.name), ["a", "c"]);
  assert.equal(rec().revision, 6);
});

test("unsaved drafts of other cases survive saving one case", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"], ["b", "2"]]);
  const [a, b] = c.state.collection.record.cases;
  c.studio.editCase(a.id, "source", "10");
  c.studio.editCase(b.id, "source", "20");
  await c.studio.saveCase(a.id);
  assert.deepEqual(c.studio.dirtyCaseIds(), [b.id]);
  assert.equal(c.state.collection.caseDrafts[b.id].source, "20");
  assert.ok(c.studio.isCollectionDirty());
});

test("duplicate case name is reported against the name field and nothing is added", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"]]);
  c.studio.editNewCase("name", "a");
  c.studio.editNewCase("source", "2");
  await c.studio.addCase();
  assert.equal(c.state.message.field, "name");
  assert.equal(c.state.collection.record.cases.length, 1);
  assert.equal(c.state.collection.newCase.source, "2"); // draft kept
});

test("a stale collection mutation is a conflict that does not apply the change", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"]]);
  const id = c.state.collection.record.id;
  const other = await c.storage.getCollection(id);
  await c.storage.updateCollection(id, other.revision, { name: "coll", description: "elsewhere" });
  const caseId = c.state.collection.record.cases[0].id;
  await c.studio.deleteCase(caseId);
  assert.equal(c.state.collectionConflict.serverCopy.description, "elsewhere");
  assert.equal(c.storage.collections.get(id).cases.length, 1);
  await c.studio.reloadCollection();
  assert.equal(c.state.collectionConflict, null);
  assert.equal(c.state.collection.record.description, "elsewhere");
  assert.equal(c.state.collection.record.revision, other.revision + 1);
});

test("reloading a collection discards unsaved case drafts", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"]]);
  const caseId = c.state.collection.record.cases[0].id;
  c.studio.editCase(caseId, "source", "999");
  assert.ok(c.studio.isCollectionDirty());
  await c.studio.reloadCollection();
  assert.ok(!c.studio.isCollectionDirty());
  assert.equal(c.state.collection.record.cases[0].source, "1");
});

test("collection metadata edit is tracked and saved", async () => {
  const c = setup();
  await collectionWithCases(c, []);
  c.studio.editCollectionMeta("description", "d");
  assert.ok(c.studio.isCollectionDirty());
  await c.studio.saveCollectionMeta();
  assert.ok(!c.studio.isCollectionDirty());
  assert.equal(c.state.collection.record.description, "d");
});

test("use the open program's source for a new case", async () => {
  const c = setup();
  await savedProgram(c, "prog", "42");
  await collectionWithCases(c, []);
  c.studio.useProgramSourceForNewCase();
  assert.equal(c.state.collection.newCase.source, "42");
  assert.equal(c.state.collection.newCase.name, "prog");
});

test("isDirty covers both a program and a collection", async () => {
  const c = setup();
  assert.ok(!c.studio.isDirty());
  await collectionWithCases(c, []);
  c.studio.editNewCase("name", "typing");
  assert.ok(c.studio.isDirty());
});

// ---- running a collection -----------------------------------------------

test("run: per-case pass/fail summary, one failure does not stop the rest", async () => {
  const c = setup();
  await collectionWithCases(c, [
    ["ok", "1"], ["bad-syntax", "syntax", "syntax"], ["wrong", "2", "value", "3"],
    ["type", "type", "type"], ["last", "9"],
  ]);
  await c.studio.runCollection();
  const run = c.state.run;
  assert.equal(run.state, "done");
  assert.deepEqual(run.results.map((r) => [r.name, r.passed]),
    [["ok", true], ["bad-syntax", true], ["wrong", false], ["type", true], ["last", true]]);
  assert.deepEqual(run.summary, { total: 5, passed: 4, failed: 1 });
  assert.deepEqual(c.rpc.calls, ["1", "syntax", "2", "type", "9"]);
});

test("run uses the stored cases, not unsaved drafts", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"]]);
  c.studio.editCase(c.state.collection.record.cases[0].id, "source", "777");
  await c.studio.runCollection();
  assert.deepEqual(c.rpc.calls, ["1"]);
  assert.ok(c.studio.isCollectionDirty()); // the draft is still there, still unsaved
});

test("edits and deletes during a run do not mislabel its results", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"], ["b", "2"], ["c", "3"]]);
  const [a, b] = c.state.collection.record.cases;
  let release;
  c.rpc.gate = new Promise((r) => { release = r; });
  const running = c.studio.runCollection();
  await new Promise((r) => setImmediate(r)); // the run is now waiting on the gate
  assert.equal(c.state.run.state, "running");
  // while the first case is in flight: edit + save one case, delete another
  c.studio.editCase(a.id, "source", "100");
  c.studio.editCase(a.id, "expectedValue", "100");
  await c.studio.saveCase(a.id);
  await c.studio.deleteCase(b.id);
  release();
  await running;
  const results = c.state.run.results;
  assert.deepEqual(results.map((r) => [r.caseId, r.name, r.source]),
    [[a.id, "a", "1"], [b.id, "b", "2"], [c.state.run.results[2].caseId, "c", "3"]]);
  assert.ok(results.every((r) => r.passed), "results judged against the snapshot they ran");
  assert.deepEqual(c.state.collection.record.cases.map((x) => x.name), ["a", "c"]);
  assert.equal(c.state.collection.record.cases[0].source, "100");
});

test("a second run request while one is running is ignored", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"]]);
  let release;
  c.rpc.gate = new Promise((r) => { release = r; });
  const first = c.studio.runCollection();
  await new Promise((r) => setImmediate(r));
  await c.studio.runCollection();
  release();
  await first;
  assert.deepEqual(c.rpc.calls, ["1"]);
});

test("an empty collection runs to 0 of 0", async () => {
  const c = setup();
  await collectionWithCases(c, []);
  await c.studio.runCollection();
  assert.deepEqual(c.state.run.summary, { total: 0, passed: 0, failed: 0 });
  assert.equal(c.state.run.state, "done");
});

test("running with the database down reports the error and starts no run", async () => {
  const c = setup();
  await collectionWithCases(c, [["a", "1"]]);
  c.storage.down = true;
  await c.studio.runCollection();
  assert.equal(c.state.run, null);
  assert.equal(c.state.service, "down");
});

test("listeners get 'draft' for keystrokes and 'structure' for state changes", async () => {
  const c = setup();
  const kinds = [];
  c.studio.subscribe((k) => kinds.push(k));
  c.studio.newProgram();
  c.studio.editProgram("name", "x");
  assert.deepEqual(kinds, ["structure", "draft"]);
});
