// Client against the REAL service. Runs only when QUEENS_URL is set (the pytest
// wrapper tests/test_client.py starts a server and sets it).

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createRpcClient, NetworkError } from "../static/js/rpc-client.js";
import { Player } from "../static/js/player.js";
import { mountApp } from "../static/js/app.js";
import { generateTrace, until } from "./fake_server.mjs";

const base = process.env.QUEENS_URL;
const skip = base ? false : "QUEENS_URL is not set";
const makeClient = () => createRpcClient({ url: `${base}/rpc` });

test("the real service's 4x4 trace equals the client-side reference model", { skip }, async () => {
  const client = makeClient();
  const { stream_id } = await client.open(4);
  const events = [];
  for (;;) {
    const result = await client.next(stream_id, 32);
    events.push(...result.events);
    if (result.done) break;
  }
  assert.deepEqual(events, generateTrace(4));
  await client.close(stream_id);
});

test("Player reaches the first 8x8 solution incrementally and the real board matches", { skip }, async () => {
  const client = makeClient();
  const player = new Player({ client, size: 8, seekBatchSize: 32 });
  const event = await player.nextSolution();
  assert.deepEqual(event.board, [0, 4, 7, 5, 2, 6, 1, 3]);
  assert.equal(player.state.solutions, 1);
  assert.equal(player.state.finished, false);
  await player.reset();
});

test("Player plays a whole 5x5 search and counts the 10 solutions", { skip }, async () => {
  const client = makeClient();
  const player = new Player({ client, size: 5, sleep: async () => {} });
  await player.play();
  assert.equal(player.state.finished, true);
  assert.equal(player.state.solutions, 10);
  assert.equal(player.state.events, generateTrace(5).length);
});

test("the player reports an unreachable server as a visible error", { skip }, async () => {
  const client = createRpcClient({ url: "http://127.0.0.1:1/rpc" });
  const player = new Player({ client, size: 4 });
  await player.step();
  assert.match(player.state.error, /Network problem/);
});

test("the served page and scripts are reachable over HTTP", { skip }, async () => {
  const page = await fetch(`${base}/`);
  assert.equal(page.status, 200);
  assert.match(await page.text(), /<script type="module" src="\/static\/js\/main\.js">/);
  for (const file of ["main.js", "app.js", "player.js", "board.js", "rpc-client.js"]) {
    const response = await fetch(`${base}/static/js/${file}`);
    assert.equal(response.status, 200, file);
    assert.match(response.headers.get("content-type"), /javascript/, file);
  }
  assert.equal((await fetch(`${base}/static/style.css`)).status, 200);
});

let JSDOM = null;
try { ({ JSDOM } = await import("jsdom")); } catch { /* optional */ }

test("full UI run against the real service: 4x4 from Start to Complete", { skip: skip || (JSDOM ? false : "jsdom is not installed") }, async () => {
  const html = readFileSync(fileURLToPath(new URL("../static/index.html", import.meta.url)), "utf8");
  const dom = new JSDOM(html);
  const doc = dom.window.document;
  doc.getElementById("size").value = "4";
  mountApp(doc, {
    url: `${base}/rpc`,
    fetchImpl: (url, init) => fetch(url, init),
    sleep: async () => {},
  });
  doc.getElementById("btn-start").dispatchEvent(new dom.window.Event("click"));
  await until(() => doc.getElementById("stat-phase").textContent === "Complete", "completion", 2000);
  assert.equal(doc.getElementById("stat-solutions").textContent, "2");
  assert.equal(doc.getElementById("stat-events").textContent, String(generateTrace(4).length));
});
