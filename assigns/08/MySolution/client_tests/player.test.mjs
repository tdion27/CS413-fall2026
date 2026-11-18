import test from "node:test";
import assert from "node:assert/strict";
import { createRpcClient } from "../static/js/rpc-client.js";
import { Player } from "../static/js/player.js";
import { createFakeServer, generateTrace, tick, until } from "./fake_server.mjs";

const TRACE4 = generateTrace(4);
const SOLUTIONS4 = [[1, 3, 0, 2], [2, 0, 3, 1]];

function setup({ size = 4, events, sleep = async () => {}, ...options } = {}) {
  const server = createFakeServer({ events, size });
  const client = createRpcClient({ fetchImpl: server.fetch });
  const changes = [];
  const seen = [];
  const player = new Player({
    client, size, sleep,
    onChange: (state) => changes.push(structuredClone(state)),
    onEvent: (event, info) => seen.push([event, info]),
    ...options,
  });
  return { server, player, changes, seen };
}

test("the reference trace for 4x4 has 2 solutions and ends with done", () => {
  assert.equal(TRACE4.filter((e) => e.event === "solution").length, 2);
  assert.deepEqual(TRACE4.at(-1), { event: "done" });
  assert.deepEqual(TRACE4.filter((e) => e.event === "solution").map((e) => e.board), SOLUTIONS4);
});

// ---------------------------------------------------------- incremental fetch

test("opening the stream and the first step request one small batch, not the trace", async () => {
  const { server, player } = setup({ batchSize: 16 });
  assert.equal(server.requests.length, 0);      // construction does nothing
  const event = await player.step();
  assert.deepEqual(event, TRACE4[0]);
  assert.deepEqual(server.requests.map((r) => r.method), ["queens.open", "queens.next"]);
  assert.equal(server.requests[1].params.limit, 16);
  assert.equal(player.buffered, 15);            // fetched ahead, not yet shown
});

test("a new batch is requested only when the buffer runs dry", async () => {
  const { server, player } = setup({ batchSize: 8 });
  for (let i = 0; i < 8; i++) await player.step();
  assert.equal(server.count("queens.next"), 1);
  await player.step();
  assert.equal(server.count("queens.next"), 2);
  assert.equal(player.state.events, 9);
});

test("playing a prefix never downloads more than that prefix plus one batch", async () => {
  const { server, player } = setup({ size: 8, batchSize: 16 });
  for (let i = 0; i < 40; i++) await player.step();
  const fetched = server.requests
    .filter((r) => r.method === "queens.next")
    .reduce((sum, r) => sum + r.params.limit, 0);
  assert.equal(server.count("queens.next"), 3);
  assert.ok(fetched <= 40 + 16);
  assert.ok(fetched < generateTrace(8).length / 100);
});

test("step reveals events strictly in order and applies their snapshots", async () => {
  const { player } = setup();
  for (let i = 0; i < 12; i++) {
    const event = await player.step();
    assert.deepEqual(event, TRACE4[i]);
    assert.deepEqual(player.state.board, event.board);
    assert.equal(player.state.events, i + 1);
  }
  const s = player.state;
  assert.equal(s.placements, TRACE4.slice(0, 12).filter((e) => e.event === "place").length);
});

test("step pauses playback (it never leaves playing on)", async () => {
  const { player } = setup();
  await player.step();
  assert.equal(player.state.playing, false);
});

// ------------------------------------------------------------------ counters

test("the counters track solutions, placements, backtracks and completion", async () => {
  const { player } = setup();
  await player.play();
  const s = player.state;
  assert.equal(s.finished, true);
  assert.equal(s.playing, false);
  assert.equal(s.solutions, 2);
  assert.equal(s.events, TRACE4.length);
  assert.equal(s.placements, TRACE4.filter((e) => e.event === "place").length);
  assert.equal(s.backtracks, TRACE4.filter((e) => e.event === "backtrack").length);
  assert.match(s.message, /Search complete/);
});

// ------------------------------------------------------------- next solution

test("next solution runs to the next solution, then the next, then to completion", async () => {
  const { server, player, seen } = setup({ seekBatchSize: 32 });
  const first = await player.nextSolution();
  assert.deepEqual(first.board, SOLUTIONS4[0]);
  assert.equal(player.state.solutions, 1);
  assert.equal(player.state.finished, false);   // a solution is not completion
  assert.equal(player.state.solution, true);
  assert.deepEqual(player.state.board, SOLUTIONS4[0]);
  assert.equal(server.requests[1].params.limit, 32);

  const second = await player.nextSolution();
  assert.deepEqual(second.board, SOLUTIONS4[1]);
  assert.equal(player.state.solutions, 2);
  assert.equal(player.state.finished, false);

  const last = await player.nextSolution();
  assert.deepEqual(last, { event: "done" });
  assert.equal(player.state.finished, true);
  assert.equal(player.state.solutions, 2);
  assert.equal(seen.length, 3);                 // one notification per call, not per skipped event
  assert.ok(seen[0][1].skipped > 10);
});

test("after completion further commands do nothing and ask the server for nothing", async () => {
  const { server, player } = setup();
  await player.play();
  const before = server.requests.length;
  assert.equal(await player.step(), null);
  assert.equal(await player.nextSolution(), null);
  await player.play();
  assert.equal(server.requests.length, before);
});

// ---------------------------------------------------------------- play/pause

test("play waits the configured delay between events", async () => {
  const delays = [];
  const { player } = setup({ delayMs: 123, sleep: async (ms) => { delays.push(ms); } });
  await player.play();
  assert.ok(delays.length >= TRACE4.length - 2);
  assert.ok(delays.every((ms) => ms === 123));
});

test("setDelay takes effect on the next wait", async () => {
  const delays = [];
  let player;
  const sleep = async (ms) => { delays.push(ms); if (delays.length === 3) player.setDelay(7); };
  ({ player } = setup({ delayMs: 50, sleep }));
  await player.play();
  assert.deepEqual(delays.slice(0, 3), [50, 50, 50]);
  assert.ok(delays.slice(3).every((ms) => ms === 7));
});

test("pause stops playback between events, and play resumes where it stopped", async () => {
  let gate;
  let waits = 0;
  // The first two waits pass at once; the third blocks until released.
  const sleep = () => (++waits <= 2 ? Promise.resolve() : new Promise((resolve) => { gate = resolve; }));
  const { player } = setup({ sleep });
  const playing = player.play();
  await until(() => gate !== undefined, "playback to reach its third wait");
  assert.equal(player.state.events, 3);
  assert.equal(player.state.playing, true);
  player.pause();
  assert.equal(player.state.playing, false);
  gate();                                  // the sleeping loop wakes up and must exit
  await playing;
  const shown = player.state.events;
  await tick(); await tick();
  assert.equal(player.state.events, shown); // nothing more was revealed

  gate = undefined;
  const resumed = player.play();
  await until(() => player.state.events > shown, "resume");
  assert.deepEqual(player.state.lastEvent, TRACE4[player.state.events - 1]);
  await until(() => gate !== undefined, "the next wait");
  player.pause();
  gate();
  await resumed;
});

test("calling play twice does not start two loops", async () => {
  const delays = [];
  let release;
  const sleep = (ms) => { delays.push(ms); return new Promise((r) => { release = r; }); };
  const { player } = setup({ sleep });
  const a = player.play();
  const b = player.play();
  await until(() => delays.length >= 1, "first wait");
  assert.equal(player.state.events, 1);
  player.pause(); release(); await a; await b;
});

// -------------------------------------------------------------- reset/restart

test("reset closes the stream, clears the buffer, and returns to the initial state", async () => {
  const { server, player } = setup();
  await player.step(); await player.step();
  const id = player.state.streamId;
  await player.reset();
  assert.equal(server.requests.at(-1).method, "queens.close");
  assert.equal(server.requests.at(-1).params.stream_id, id);
  assert.deepEqual(server.openStreams(), []);
  const s = player.state;
  assert.equal(s.streamId, null);
  assert.equal(s.events, 0);
  assert.deepEqual(s.board, []);
  assert.equal(s.solutions, 0);
  assert.equal(player.buffered, 0);
  assert.match(s.message, /Press Start/);
});

test("reset before anything was opened sends no request", async () => {
  const { server, player } = setup();
  await player.reset();
  assert.equal(server.requests.length, 0);
});

test("a response that arrives after reset is discarded", async () => {
  const { server, player } = setup();
  await player.step();                               // stream open, buffer filled
  for (let i = 0; i < 15; i++) await player.step();  // drain the 16-event batch
  const release = server.holdNext("queens.next");
  const pending = player.step();                     // needs a new batch: now in flight
  await until(() => server.count("queens.next") === 2, "second fetch");
  await player.reset();                              // user presses Reset meanwhile
  release();
  await pending;
  assert.equal(player.state.events, 0);
  assert.equal(player.state.streamId, null);
  assert.equal(player.buffered, 0);
});

test("a stream opened while reset happens is released, not adopted", async () => {
  const { server, player } = setup();
  const release = server.holdNext("queens.open");
  const pending = player.step();
  await until(() => server.count("queens.open") === 1, "open in flight");
  await player.reset();
  release();
  await pending;
  await until(() => server.count("queens.close") >= 1, "orphan closed");
  assert.equal(player.state.streamId, null);
  assert.deepEqual(server.openStreams(), []);
});

test("start after completion restarts with a fresh stream", async () => {
  const { server, player } = setup();
  await player.play();
  assert.equal(player.state.finished, true);
  const firstId = player.state.streamId;
  await player.start();
  assert.equal(player.state.finished, true);        // played to the end again
  assert.equal(player.state.solutions, 2);          // counted from zero, not 4
  assert.notEqual(player.state.streamId, firstId);
  assert.equal(server.count("queens.open"), 2);
  assert.equal(server.count("queens.close"), 1);
});

test("setSize discards the search and the next open uses the new size", async () => {
  const { server, player } = setup();
  await player.step();
  await player.setSize(6);
  assert.equal(player.state.size, 6);
  assert.equal(player.state.streamId, null);
  await player.step();
  assert.deepEqual(server.requests.filter((r) => r.method === "queens.open").map((r) => r.params.size), [4, 6]);
});

// ------------------------------------------------------------------- errors

test("a network failure is shown, stops playback, and does not throw", async () => {
  const { server, player } = setup();
  await player.step();
  for (let i = 0; i < 15; i++) await player.step();
  server.failNext("queens.next", "network");
  const result = await player.step();
  assert.equal(result, null);
  assert.match(player.state.error, /Network problem/);
  assert.equal(player.state.playing, false);
  assert.equal(player.state.events, 16);            // nothing half-applied
});

test("pressing Step again after a failure retries and clears the error", async () => {
  const { server, player } = setup();
  server.failNext("queens.open", "network");
  assert.equal(await player.step(), null);
  assert.match(player.state.error, /Network problem/);
  assert.equal(player.state.streamId, null);
  const event = await player.step();
  assert.deepEqual(event, TRACE4[0]);
  assert.equal(player.state.error, null);
});

test("a failure during play stops the loop; Play retries", async () => {
  const { server, player } = setup({ batchSize: 4 });
  server.failNext("queens.next", "network");
  await player.play();
  assert.match(player.state.error, /Network problem/);
  assert.equal(player.state.playing, false);
  assert.equal(player.state.events, 0);
  await player.play();                               // retry
  assert.equal(player.state.error, null);
  assert.equal(player.state.finished, true);
});

test("next solution reports a failure and can be retried", async () => {
  const { server, player } = setup({ seekBatchSize: 8 });
  server.failNext("queens.next", "http500");
  assert.equal(await player.nextSolution(), null);
  assert.match(player.state.error, /HTTP 500/);
  const solution = await player.nextSolution();
  assert.deepEqual(solution.board, SOLUTIONS4[0]);
  assert.equal(player.state.error, null);
});

test("an expired or closed stream gets a message telling the user to reset", async () => {
  const { server, player } = setup();
  server.failNext("queens.next", "unknown-stream");
  await player.step();
  assert.match(player.state.error, /expired or was closed.*Reset/);
});

test("other RPC failures and malformed responses are reported", async () => {
  for (const [kind, pattern] of [
    ["too-many", /too many open searches/],
    ["internal", /rejected the request \(-32603\)/],
    ["http500", /HTTP 500/],
    ["notjson", /not JSON/],
  ]) {
    const { server, player } = setup();
    server.failNext("queens.open", kind);
    await player.step();
    assert.match(player.state.error, pattern, kind);
  }
});

// --------------------------------------------------------------- concurrency

test("overlapping commands are serialised: one open, events consumed in order", async () => {
  const { server, player } = setup();
  const results = await Promise.all([player.step(), player.step(), player.step()]);
  assert.deepEqual(results, TRACE4.slice(0, 3));
  assert.equal(server.count("queens.open"), 1);
  assert.equal(player.state.events, 3);
});

test("onChange fires for every visible state change", async () => {
  const { player, changes } = setup();
  await player.step();
  assert.ok(changes.length >= 1);
  assert.equal(changes.at(-1).events, 1);
});
