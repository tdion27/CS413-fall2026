// Runner: expectation matching, error classification, isolation, continuation.

import test from "node:test";
import assert from "node:assert/strict";
import { matches, outcomeFromError, outcomeFromResult, runCases, summarize } from "../static/js/runner.js";
import { RpcFailure, SYNTAX_ERROR, TYPE_ERROR, TIMEOUT } from "../static/js/rpc-client.js";
import { NetworkError } from "../static/js/storage-adapter.js";

const value = (v) => ({ kind: "value", value: v });
const err = (c) => ({ kind: "error", category: c });
const rpcFail = (code) => new RpcFailure({ code, message: `code ${code}` });

test("value expectation needs a successful run with exactly equal text", () => {
  assert.ok(matches(value("720"), outcomeFromResult({ type: "sint", value: "720" })));
  assert.ok(!matches(value("720"), outcomeFromResult({ type: "sint", value: "720 " })));
  assert.ok(!matches(value("720"), outcomeFromResult({ type: "sint", value: "72" })));
  assert.ok(matches(value(""), outcomeFromResult({ type: "unit", value: "" })));
});

test("error expectations match only their own category", () => {
  const syntax = outcomeFromError(rpcFail(SYNTAX_ERROR));
  const type = outcomeFromError(rpcFail(TYPE_ERROR));
  assert.deepEqual([syntax.kind, syntax.category, type.category], ["error", "syntax", "type"]);
  assert.ok(matches(err("syntax"), syntax) && !matches(err("syntax"), type));
  assert.ok(matches(err("type"), type) && !matches(err("type"), syntax));
});

test("a value is never an expected error and an error is never an expected value", () => {
  assert.ok(!matches(err("syntax"), outcomeFromResult({ type: "sint", value: "1" })));
  assert.ok(!matches(value("1"), outcomeFromError(rpcFail(SYNTAX_ERROR))));
});

test("timeout, transport failure and unexpected server error match nothing", () => {
  const outcomes = [
    outcomeFromError(rpcFail(TIMEOUT)),
    outcomeFromError(new NetworkError("down")),
    outcomeFromError(rpcFail(-32603)),
    outcomeFromError(new Error("boom")),
  ];
  assert.deepEqual(outcomes.map((o) => o.reason), ["timeout", "transport", "server", "server"]);
  for (const o of outcomes) {
    assert.equal(o.kind, "failure");
    for (const e of [value(""), value("x"), err("syntax"), err("type")]) assert.ok(!matches(e, o));
  }
});

const cases = () => [
  { id: "c1", name: "ok", source: "1+1", expected: value("2") },
  { id: "c2", name: "syn", source: "if", expected: err("syntax") },
  { id: "c3", name: "wrong", source: "1+2", expected: value("4") },
  { id: "c4", name: "slow", source: "loop", expected: value("0") },
  { id: "c5", name: "after", source: "2+2", expected: value("4") },
];

const fakeInterpret = async (source) => {
  switch (source) {
    case "1+1": return { type: "sint", value: "2" };
    case "1+2": return { type: "sint", value: "3" };
    case "2+2": return { type: "sint", value: "4" };
    case "if": throw rpcFail(SYNTAX_ERROR);
    default: throw rpcFail(TIMEOUT);
  }
};

test("one failure never stops the remaining cases", async () => {
  const results = await runCases(cases(), fakeInterpret);
  assert.deepEqual(results.map((r) => [r.caseId, r.passed]), [
    ["c1", true], ["c2", true], ["c3", false], ["c4", false], ["c5", true],
  ]);
  assert.deepEqual(summarize(results), { total: 5, passed: 3, failed: 2 });
});

test("an interpret function that throws something odd is contained", async () => {
  const results = await runCases(cases().slice(0, 2), async () => { throw "string error"; });
  assert.equal(results.length, 2);
  assert.ok(results.every((r) => !r.passed && r.outcome.kind === "failure"));
});

test("each result carries the case id, name, source and expectation that produced it", async () => {
  const results = await runCases(cases(), fakeInterpret);
  const wrong = results.find((r) => r.caseId === "c3");
  assert.deepEqual(
    [wrong.name, wrong.source, wrong.expected, wrong.outcome.value],
    ["wrong", "1+2", value("4"), "3"],
  );
});

test("edits made while the run is in flight cannot mislabel results", async () => {
  const live = cases();
  const results = await runCases(live, async (source) => {
    // the user edits every case (and reorders them) in the middle of the run
    for (const c of live) { c.source = "9+9"; c.name = "EDITED"; c.expected = value("18"); }
    live.reverse();
    return fakeInterpret(source);
  });
  assert.deepEqual(results.map((r) => r.caseId), ["c1", "c2", "c3", "c4", "c5"]);
  assert.deepEqual(results.map((r) => r.name), ["ok", "syn", "wrong", "slow", "after"]);
  assert.deepEqual(results.map((r) => r.source), ["1+1", "if", "1+2", "loop", "2+2"]);
  assert.deepEqual(results[2].expected, value("4"));
  assert.deepEqual(results.map((r) => r.passed), [true, true, false, false, true]);
});

test("results are reported as they finish", async () => {
  const seen = [];
  await runCases(cases(), fakeInterpret, { onResult: (r, i) => seen.push([i, r.caseId]) });
  assert.deepEqual(seen.map(([i]) => i), [0, 1, 2, 3, 4]);
});

test("an empty collection runs to an empty summary", async () => {
  const results = await runCases([], fakeInterpret);
  assert.deepEqual(summarize(results), { total: 0, passed: 0, failed: 0 });
});
