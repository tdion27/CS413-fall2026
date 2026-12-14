// UI layer in jsdom with the fake storage: indicators, conflict panel,
// confirmations, run table. The real services are covered by integration.test.js.

import test from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";
import { fakeStorage, fakeRpc } from "./fakes.js";

const dom = new JSDOM('<!doctype html><div id="app"></div>', { pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
const { createStudio } = await import("../static/js/studio.js");
const { mountUi } = await import("../static/js/ui.js");

function mount({ confirmAnswer = true } = {}) {
  document.getElementById("app").replaceChildren();
  const storage = fakeStorage();
  const rpc = fakeRpc();
  const studio = createStudio({ storage, rpc });
  const confirms = [];
  mountUi(document.getElementById("app"), studio, {
    confirmFn: (text) => { confirms.push(text); return confirmAnswer; },
  });
  return { storage, rpc, studio, confirms };
}

const q = (sel) => document.querySelector(sel);
const btn = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent === text);
const click = (el) => el.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true }));
const type = (key, value) => {
  const el = q(`[data-key="${key}"]`);
  el.value = value;
  el.dispatchEvent(new dom.window.Event("input", { bubbles: true }));
};
const tick = () => new Promise((r) => setTimeout(r, 0));
const settle = async () => { await tick(); await tick(); await tick(); };

test("the notice explains password/session management and durable storage", () => {
  mount();
  const text = q(".notice").textContent;
  assert.match(text, /manages your password and session/);
  assert.match(text, /survive page reloads and service restarts/);
  assert.match(text, /backup/);
  assert.doesNotMatch(text, /cleared when the service stops/);
});

test("the page has no stray text nodes (a null renderer once printed the word \"null\")", () => {
  mount();
  const app = document.getElementById("app");
  const stray = [...app.childNodes].filter((n) => n.nodeType === 3);
  assert.deepEqual(stray.map((n) => n.textContent), []);
  assert.doesNotMatch(app.textContent, /\bnull\b/);
});

test("a new program shows unsaved edits, then a saved revision", async () => {
  mount();
  click(btn("New program"));
  assert.ok(btn("Save").disabled, "nothing to save yet");
  type("prog-name", "p");
  type("prog-source", "1");
  assert.match(q(".badge").textContent, /Unsaved changes/);
  assert.ok(!btn("Save").disabled);
  click(btn("Save"));
  await settle();
  assert.match(q(".badge").textContent, /Saved · revision 1/);
  assert.ok(btn("Save").disabled);
  assert.deepEqual([...document.querySelectorAll(".sidebar .item")].map((b) => b.textContent), ["p"]);
});

test("typing does not rebuild the text box (focus and caret survive)", () => {
  mount();
  click(btn("New program"));
  const box = q('[data-key="prog-source"]');
  box.focus();
  type("prog-source", "abc");
  assert.equal(q('[data-key="prog-source"]'), box, "same element, not re-created");
  assert.equal(document.activeElement, box);
});

test("field validation errors appear next to their field", async () => {
  mount();
  click(btn("New program"));
  type("prog-source", "1");
  click(btn("Save"));
  await settle();
  const err = q(".field-error");
  assert.ok(err);
  assert.match(err.parentElement.textContent, /Name/);
});

test("stale save: conflict panel, my text stays, reload server copy resolves it", async () => {
  const ctx = mount();
  click(btn("New program"));
  type("prog-name", "p"); type("prog-source", "mine"); click(btn("Save"));
  await settle();
  const id = ctx.studio.state.program.id;
  await ctx.storage.updateProgram(id, 1, { name: "p", source: "theirs", description: "" });
  type("prog-source", "mine-2");
  click(btn("Save"));
  await settle();
  assert.ok(q(".conflict"));
  assert.match(q(".conflict").textContent, /Nothing was overwritten/);
  assert.equal(q('[data-key="prog-source"]').value, "mine-2");
  assert.equal(ctx.storage.programs.get(id).source, "theirs");
  click(btn("Reload server copy"));
  await settle();
  assert.equal(q(".conflict"), null);
  assert.equal(q('[data-key="prog-source"]').value, "theirs");
});

test("overwrite after a conflict asks for confirmation first", async () => {
  const ctx = mount({ confirmAnswer: false });
  click(btn("New program"));
  type("prog-name", "p"); type("prog-source", "v1"); click(btn("Save"));
  await settle();
  await ctx.storage.updateProgram(ctx.studio.state.program.id, 1, { name: "p", source: "theirs", description: "" });
  type("prog-source", "mine"); click(btn("Save"));
  await settle();
  click(btn("Save my version over it"));
  await settle();
  assert.equal(ctx.confirms.length, 1);
  assert.equal(ctx.storage.programs.get(ctx.studio.state.program.id).source, "theirs", "declined: nothing overwritten");
});

test("switching programs with unsaved edits asks, and a refusal keeps the edits", async () => {
  const ctx = mount({ confirmAnswer: false });
  await ctx.storage.createProgram({ name: "other", source: "o", description: "" });
  await ctx.studio.refreshPrograms();
  click(btn("New program"));
  type("prog-name", "draft");
  click([...document.querySelectorAll(".sidebar .item")][0]);
  await settle();
  assert.equal(ctx.confirms.length, 1);
  assert.match(ctx.confirms[0], /unsaved edits/);
  assert.equal(q('[data-key="prog-name"]').value, "draft");
});

test("network error banner says edits are kept; status chip turns down", async () => {
  const ctx = mount();
  click(btn("New program"));
  type("prog-name", "p"); type("prog-source", "1");
  ctx.storage.down = true;
  click(btn("Save"));
  await settle();
  assert.match(q("#message").textContent, /unsaved edits are still here/);
  assert.ok(q(".chip-down"));
  assert.equal(q('[data-key="prog-name"]').value, "p");
});

async function openCollectionTab(ctx) {
  click(document.querySelector("[role=tab]:nth-child(2)"));
  type("new-coll-name", "coll");
  click(btn("Create collection"));
  await settle();
}

test("collection: add cases, per-case unsaved badge, expectation controls", async () => {
  const ctx = mount();
  await openCollectionTab(ctx);
  type("new-case-name", "one"); type("new-case-source", "1"); type("new-case-value", "1");
  click(btn("Add case"));
  await settle();
  assert.equal(document.querySelectorAll(".case").length, 1);
  assert.equal(document.querySelectorAll(".case .badge-dirty").length, 0);
  const caseId = ctx.studio.state.collection.record.cases[0].id;
  type(`case-${caseId}-name`, "one!");
  assert.equal(document.querySelectorAll(".case .badge-dirty").length, 1);
  const kind = q(`[data-key="case-${caseId}-kind"]`);
  kind.value = "syntax";
  kind.dispatchEvent(new dom.window.Event("change", { bubbles: true }));
  assert.ok(q(`[data-key="case-${caseId}-value"]`).hidden, "no value box for an error expectation");
});

test("running a collection shows a per-case PASS/FAIL table and a summary", async () => {
  const ctx = mount();
  await openCollectionTab(ctx);
  for (const [name, source, kind, value] of [["ok", "5", "value", "5"], ["bad", "5", "value", "6"], ["syn", "syntax", "syntax", ""]]) {
    type("new-case-name", name); type("new-case-source", source);
    const sel = q('[data-key="new-case-kind"]'); sel.value = kind; sel.dispatchEvent(new dom.window.Event("change", { bubbles: true }));
    if (kind === "value") type("new-case-value", value);
    click(btn("Add case"));
    await settle();
  }
  click(btn("Run collection with LAMBDA3"));
  await settle();
  assert.match(q(".run h3").textContent, /2 of 3 passed, 1 failed/);
  assert.deepEqual([...document.querySelectorAll(".run tbody tr")].map((r) => r.className), ["pass", "fail", "pass"]);
  assert.match(q('.run tr.fail').textContent, /value "6"/);
});

test("a result is marked when its case was edited after the run", async () => {
  const ctx = mount();
  await openCollectionTab(ctx);
  type("new-case-name", "a"); type("new-case-source", "1"); type("new-case-value", "1");
  click(btn("Add case"));
  await settle();
  click(btn("Run collection with LAMBDA3"));
  await settle();
  const caseId = ctx.studio.state.collection.record.cases[0].id;
  type(`case-${caseId}-source`, "2");
  click(btn("Save case"));
  await settle();
  assert.match(q(".run tbody").textContent, /edited since this run/);
});

test("collection conflict panel offers reload and does not apply the change", async () => {
  const ctx = mount();
  await openCollectionTab(ctx);
  const rec = ctx.studio.state.collection.record;
  await ctx.storage.updateCollection(rec.id, rec.revision, { name: "coll", description: "elsewhere" });
  type("new-case-name", "a"); type("new-case-source", "1"); type("new-case-value", "1");
  click(btn("Add case"));
  await settle();
  assert.match(q(".conflict").textContent, /Nothing was overwritten/);
  assert.equal(ctx.storage.collections.get(rec.id).cases.length, 0);
  click(btn("Reload server copy"));
  await settle();
  assert.equal(q(".conflict"), null);
  assert.equal(q('[data-key="coll-desc"]').value, "elsewhere");
});
