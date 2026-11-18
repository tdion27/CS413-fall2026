import test from "node:test";
import assert from "node:assert/strict";
import { cellStates, describeEvent, explainConflict, speedToDelay } from "../static/js/board.js";

test("explainConflict: same column, both diagonals, and safe", () => {
  assert.deepEqual(explainConflict(2, 1, [2]), { row: 0, kind: "column" });
  assert.deepEqual(explainConflict(2, 1, [1]), { row: 0, kind: "diagonal" });
  assert.deepEqual(explainConflict(2, 1, [3]), { row: 0, kind: "diagonal" });
  assert.deepEqual(explainConflict(2, 2, [0, 5]), { row: 0, kind: "diagonal" });
  assert.equal(explainConflict(2, 1, [0]), null);
  assert.equal(explainConflict(0, 0, []), null);
});

test("explainConflict reports the nearest conflicting queen first", () => {
  // row 2, column 2: row 1 (col 0) is safe; row 0 (col 2) shares the column
  assert.deepEqual(explainConflict(2, 2, [2, 0]), { row: 0, kind: "column" });
  // both rows conflict: nearest (row 1, diagonal) wins
  assert.deepEqual(explainConflict(2, 2, [2, 3]), { row: 1, kind: "diagonal" });
});

test("describeEvent has one sentence per event kind", () => {
  const board = [1, 3];
  assert.match(describeEvent({ event: "try", column: 0, row: 2, board }, 4), /Try row 3, column 1/);
  assert.match(describeEvent({ event: "place", column: 0, row: 2, board: [1, 3, 0] }, 4), /place a queen at row 3, column 1/);
  assert.match(describeEvent({ event: "reject", column: 2, row: 2, board }, 4), /Reject row 3, column 3: .*diagonal.*row 2/);
  assert.match(describeEvent({ event: "reject", column: 3, row: 2, board }, 4), /shares a column with the queen in row 2/);
  assert.match(describeEvent({ event: "backtrack", column: 0, row: 2, board }, 4), /Backtrack: remove the queen at row 3, column 1/);
  assert.match(describeEvent({ event: "solution", board: [1, 3, 0, 2] }, 4), /Solution: 2 4 1 3/);
  assert.match(describeEvent({ event: "done" }, 4), /Search complete/);
});

test("speedToDelay is monotonic, clamped, and tolerant of junk", () => {
  const delays = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(speedToDelay);
  for (let i = 1; i < delays.length; i++) assert.ok(delays[i] < delays[i - 1]);
  assert.equal(speedToDelay(0), speedToDelay(1));
  assert.equal(speedToDelay(99), speedToDelay(10));
  assert.equal(speedToDelay("abc"), speedToDelay(1));
});

const find = (cells, row, column) => cells.find((c) => c.row === row && c.column === column);

test("cellStates: grid shape and checkerboard colouring", () => {
  const cells = cellStates({ size: 8, board: [], marker: null, solution: false });
  assert.equal(cells.length, 64);
  assert.equal(find(cells, 0, 0).dark, false);
  assert.equal(find(cells, 0, 1).dark, true);
  assert.equal(find(cells, 1, 0).dark, true);
  assert.ok(cells.every((c) => c.classes.length === 0 && c.glyph === ""));
});

test("cellStates: each event kind has its own visual state", () => {
  const mk = (marker, board) => cellStates({ size: 4, board, marker, solution: false });
  const tried = find(mk({ event: "try", row: 1, column: 2 }, [0]), 1, 2);
  assert.deepEqual(tried.classes, ["try"]);
  assert.equal(tried.glyph, "?");

  const placed = find(mk({ event: "place", row: 1, column: 2 }, [0, 2]), 1, 2);
  assert.deepEqual(placed.classes, ["queen", "place"]);

  const rejected = mk({ event: "reject", row: 1, column: 1 }, [0]);
  assert.deepEqual(find(rejected, 1, 1).classes, ["reject"]);
  assert.equal(find(rejected, 1, 1).glyph, "✕");
  assert.ok(find(rejected, 0, 0).classes.includes("attacker"), "the attacking queen is highlighted");

  const back = find(mk({ event: "backtrack", row: 1, column: 2 }, [0]), 1, 2);
  assert.deepEqual(back.classes, ["backtrack"]);
  assert.equal(back.glyph, "↩");

  const solved = cellStates({ size: 4, board: [1, 3, 0, 2], marker: null, solution: true });
  const queens = solved.filter((c) => c.classes.includes("queen"));
  assert.equal(queens.length, 4);
  assert.ok(queens.every((c) => c.classes.includes("solution")));
});

test("cellStates: queens come from the snapshot and every state has a text label", () => {
  const cells = cellStates({ size: 5, board: [4, 2], marker: null, solution: false });
  assert.deepEqual(cells.filter((c) => c.glyph).map((c) => [c.row, c.column]), [[0, 4], [1, 2]]);
  assert.ok(cells.every((c) => /^row \d+, column \d+/.test(c.label)));
});
