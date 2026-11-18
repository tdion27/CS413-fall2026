// Browser-control tests: the real index.html and app.js running under jsdom
// with a scripted fake service. Skipped (with a reason) if jsdom is not
// installed; run `npm install` once to enable them.

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { mountApp } from "../static/js/app.js";
import { createFakeServer, generateTrace, tick, until } from "./fake_server.mjs";

let JSDOM = null;
try {
  ({ JSDOM } = await import("jsdom"));
} catch {
  /* reported by the skip reason below */
}
const skip = JSDOM ? false : "jsdom is not installed (run `npm install` in MySolution/)";
const html = readFileSync(fileURLToPath(new URL("../static/index.html", import.meta.url)), "utf8");

function page({ size = 4, sleep = async () => {}, events } = {}) {
  const dom = new JSDOM(html); // scripts are not run: we mount the app ourselves
  const doc = dom.window.document;
  const server = createFakeServer({ size, events });
  doc.getElementById("size").value = String(size);
  const app = mountApp(doc, { fetchImpl: server.fetch, sleep });
  const $ = (id) => doc.getElementById(id);
  const click = (id) => $(id).dispatchEvent(new dom.window.Event("click", { bubbles: true }));
  const cells = () => [...doc.querySelectorAll("#board .cell")];
  const classesOf = (cls) => cells().filter((c) => c.classList.contains(cls));
  const text = (id) => $(id).textContent;
  return { dom, doc, server, app, $, click, cells, classesOf, text };
}

const TRACE4 = generateTrace(4);

test("initial page: 8x8 board, all five controls, status and counters", { skip }, () => {
  const { $, cells, text } = page({ size: 8 });
  assert.equal(cells().length, 64);
  for (const id of ["btn-start", "btn-step", "btn-play", "btn-next", "btn-reset"]) {
    assert.ok($(id), id);
  }
  assert.equal(text("btn-start"), "Start");
  assert.equal(text("btn-play"), "Play");
  assert.match(text("status"), /Press Start/);
  assert.equal(text("stat-solutions"), "0");
  assert.equal(text("stat-phase"), "Not started");
  assert.equal($("error").hidden, true);
});

test("changing the size rebuilds the board and discards the search", { skip }, async () => {
  const { $, cells, doc, dom, click } = page({ size: 4 });
  assert.equal(cells().length, 16);
  $("size").value = "6";
  $("size").dispatchEvent(new dom.window.Event("change", { bubbles: true }));
  await tick();
  assert.equal(cells().length, 36);
});

test("Step: one click reveals exactly one event and requests a small batch", { skip }, async () => {
  const { click, server, text, classesOf } = page();
  click("btn-step");
  await until(() => text("stat-events") === "1", "first event");
  assert.match(text("status"), /Try row 1, column 1/);
  assert.equal(classesOf("try").length, 1);
  assert.deepEqual(server.requests.map((r) => r.method), ["queens.open", "queens.next"]);
  assert.ok(server.requests[1].params.limit <= 32);
  click("btn-step");
  await until(() => text("stat-events") === "2", "second event");
  assert.match(text("status"), /place a queen at row 1, column 1/);
  assert.equal(classesOf("place").length, 1);
  assert.equal(classesOf("queen").length, 1);
});

test("every event kind has a distinct visual state on the board", { skip }, async () => {
  const { click, text, classesOf } = page();
  const seen = new Set();
  const wanted = ["try", "place", "reject", "backtrack", "solution"];
  for (let i = 1; i <= TRACE4.length && seen.size < wanted.length; i++) {
    click("btn-step");
    await until(() => text("stat-events") === String(i), `event ${i}`);
    for (const cls of wanted) if (classesOf(cls).length > 0) seen.add(cls);
  }
  assert.deepEqual([...seen].sort(), [...wanted].sort());
});

test("Play/Pause: the button toggles, and pausing stops new events", { skip }, async () => {
  let gate; let waits = 0;
  const sleep = () => (++waits <= 2 ? Promise.resolve() : new Promise((r) => { gate = r; }));
  const { click, text, $ } = page({ sleep });
  click("btn-play");
  await until(() => gate !== undefined, "playback running");
  assert.equal(text("btn-play"), "Pause");
  assert.equal($("btn-play").getAttribute("aria-pressed"), "true");
  assert.equal(text("stat-phase"), "Running");
  click("btn-play"); // pause
  assert.equal(text("btn-play"), "Play");
  assert.equal(text("stat-phase"), "Paused");
  gate();
  await tick(); await tick();
  const shown = text("stat-events");
  await tick(); await tick();
  assert.equal(text("stat-events"), shown);
});

test("Next solution stops at a solution, which is not the same as completion", { skip }, async () => {
  const { click, text, classesOf, $ } = page();
  click("btn-next");
  await until(() => text("stat-solutions") === "1", "first solution");
  assert.equal(classesOf("queen").length, 4);
  assert.equal(classesOf("solution").length, 4);
  assert.equal(text("stat-phase"), "Paused");          // search is NOT complete
  assert.match(text("status"), /Solution: 2 4 1 3 \(solution 1\)/);
  assert.equal($("btn-next").disabled, false);
  click("btn-next");
  await until(() => text("stat-solutions") === "2", "second solution");
  assert.equal(text("stat-phase"), "Paused");
  click("btn-next");
  await until(() => text("stat-phase") === "Complete", "completion");
  assert.equal(text("stat-solutions"), "2");
  assert.match(text("status"), /Search complete/);
});

test("after completion the stepping controls are disabled and Start offers a restart", { skip }, async () => {
  const { click, text, $ } = page();
  click("btn-start");
  await until(() => text("stat-phase") === "Complete", "completion");
  assert.equal($("btn-step").disabled, true);
  assert.equal($("btn-play").disabled, true);
  assert.equal($("btn-next").disabled, true);
  assert.equal(text("btn-start"), "Restart");
  assert.equal(text("stat-solutions"), "2");

  click("btn-start"); // restart
  await until(() => text("stat-phase") === "Complete" && text("stat-solutions") === "2", "second run");
  assert.equal(text("stat-events"), String(TRACE4.length));
});

test("Reset clears the board, counters and log, and closes the stream", { skip }, async () => {
  const { click, text, server, classesOf, doc } = page();
  click("btn-next");
  await until(() => text("stat-solutions") === "1", "a solution");
  assert.ok(doc.querySelectorAll("#log li").length > 0);
  click("btn-reset");
  await until(() => server.count("queens.close") === 1, "close");
  assert.equal(text("stat-solutions"), "0");
  assert.equal(text("stat-events"), "0");
  assert.equal(text("stat-phase"), "Not started");
  assert.equal(classesOf("queen").length, 0);
  assert.equal(doc.querySelectorAll("#log li").length, 0);
  assert.match(text("status"), /Press Start/);
  assert.equal(text("btn-start"), "Start");
});

test("the event log records events and is capped", { skip }, async () => {
  const { click, text, doc } = page({ size: 8 });
  for (let i = 1; i <= 5; i++) {
    click("btn-step");
    await until(() => text("stat-events") === String(i), `event ${i}`);
  }
  const lines = [...doc.querySelectorAll("#log li")].map((li) => li.textContent);
  assert.equal(lines.length, 5);
  assert.match(lines[0], /^#1 Try row 1, column 1/);
});

test("RPC failures are shown in a visible alert, and the next click retries", { skip }, async () => {
  for (const kind of ["network", "http500", "unknown-stream", "internal"]) {
    const { click, text, $, server, doc } = page();
    server.failNext("queens.open", kind === "unknown-stream" ? "internal" : kind);
    click("btn-step");
    await until(() => $("error").hidden === false, `error for ${kind}`);
    assert.ok($("error").textContent.length > 10, kind);
    assert.equal($("error").getAttribute("role"), "alert");
    assert.match(doc.querySelector("#log li.error").textContent, /\S/);
    click("btn-step");   // retry
    await until(() => $("error").hidden === true, "error cleared");
    assert.equal(text("stat-events"), "1");
  }
});

test("a lost connection during Play shows the error and stops playback", { skip }, async () => {
  const { click, text, $, server } = page();
  click("btn-step");
  await until(() => text("stat-events") === "1", "first event");
  for (let i = 0; i < 20; i++) { // exhaust the first batch so the next step must fetch
    click("btn-step");
    await until(() => text("stat-events") === String(i + 2), "event");
  }
  server.failNext("queens.next", "network");
  click("btn-play");
  await until(() => $("error").hidden === false, "network error");
  assert.match($("error").textContent, /Network problem/);
  assert.equal(text("btn-play"), "Play");
  assert.equal(text("stat-phase"), "Paused");
});

test("the speed slider updates its label and the playback delay", { skip }, () => {
  const { $, dom, app, text } = page();
  const before = app.player.delayMs;
  $("speed").value = "10";
  $("speed").dispatchEvent(new dom.window.Event("input", { bubbles: true }));
  assert.ok(app.player.delayMs < before);
  assert.match($("speed-label").textContent, /^\d+ ms per event$/);
});

test("the page text states the search is streamed incrementally and offers a legend", { skip }, ({ }) => {
  const { doc } = page();
  assert.match(doc.querySelector(".lede").textContent, /one event at a time/);
  assert.equal(doc.querySelectorAll(".legend li").length, 5);
});
