// Runs stored test cases through the LAMBDA3 service and compares each
// outcome with the stored expectation. Pure logic: no DOM, no database access.
//
// A case is run from a SNAPSHOT taken when the run starts, and every result
// carries that snapshot's case id, name, source and expectation. Edits made
// while the run is in flight therefore cannot change what a result says it
// tested.

import { NetworkError } from "./storage-adapter.js";
import { RpcFailure, SYNTAX_ERROR, TYPE_ERROR, TIMEOUT } from "./rpc-client.js";

// Outcome kinds:
//   { kind: "value",   value, type }
//   { kind: "error",   category: "syntax" | "type", message }
//   { kind: "failure", reason: "timeout" | "transport" | "server", message }
// A failure (timeout, transport problem, unexpected server error) never
// matches any expectation.

export function outcomeFromResult(result) {
  return { kind: "value", value: result.value, type: result.type };
}

export function outcomeFromError(error) {
  if (error instanceof RpcFailure) {
    if (error.code === SYNTAX_ERROR) return { kind: "error", category: "syntax", message: error.message };
    if (error.code === TYPE_ERROR) return { kind: "error", category: "type", message: error.message };
    if (error.code === TIMEOUT) return { kind: "failure", reason: "timeout", message: error.message };
    return { kind: "failure", reason: "server", message: error.message };
  }
  if (error instanceof NetworkError) {
    return { kind: "failure", reason: "transport", message: error.message };
  }
  return { kind: "failure", reason: "server", message: String(error && error.message || error) };
}

// A value expectation matches only a successful run whose formatted value is
// exactly equal; an error expectation matches only that category.
export function matches(expected, outcome) {
  if (expected.kind === "value") return outcome.kind === "value" && outcome.value === expected.value;
  if (expected.kind === "error") return outcome.kind === "error" && outcome.category === expected.category;
  return false;
}

export function summarize(results) {
  const passed = results.filter((r) => r.passed).length;
  return { total: results.length, passed, failed: results.length - passed };
}

/**
 * Run every case of `cases` (array of case records) one after another.
 * `interpret(source)` is the LAMBDA3 call. One failing or throwing case never
 * stops the rest. `onResult(result, index)` is called as each finishes.
 */
export async function runCases(cases, interpret, { onResult } = {}) {
  const snapshot = structuredClone(cases); // later edits cannot reach into the run
  const results = [];
  for (const [index, testCase] of snapshot.entries()) {
    let outcome;
    try {
      outcome = outcomeFromResult(await interpret(testCase.source));
    } catch (error) {
      outcome = outcomeFromError(error);
    }
    const result = {
      caseId: testCase.id,
      name: testCase.name,
      source: testCase.source,
      expected: testCase.expected,
      outcome,
      passed: matches(testCase.expected, outcome),
    };
    results.push(result);
    if (onResult) onResult(result, index);
  }
  return results;
}
