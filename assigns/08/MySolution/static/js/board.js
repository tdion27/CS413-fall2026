// Pure board logic: no DOM, no network. Everything here is a function of the
// event snapshots the server sends, so it can be tested directly.

/** Why does a queen at (row, column) conflict with `board` (index = row)?
 *  Checks the nearest queen first, like the solver. Returns
 *  { row, kind: "column" | "diagonal" } or null if the square is safe. */
export function explainConflict(column, row, board) {
  for (let r = Math.min(row, board.length) - 1; r >= 0; r--) {
    const c = board[r];
    if (c === column) return { row: r, kind: "column" };
    if (Math.abs(c - column) === Math.abs(r - row)) return { row: r, kind: "diagonal" };
  }
  return null;
}

/** One human-readable sentence per event. */
export function describeEvent(event, size) {
  const at = (e) => `row ${e.row + 1}, column ${e.column + 1}`;
  switch (event.event) {
    case "try":
      return `Try ${at(event)}`;
    case "place":
      return `Safe: place a queen at ${at(event)}`;
    case "reject": {
      const why = explainConflict(event.column, event.row, event.board);
      const detail = why
        ? why.kind === "column"
          ? `shares a column with the queen in row ${why.row + 1}`
          : `is on a diagonal with the queen in row ${why.row + 1}`
        : "conflicts with an earlier queen";
      return `Reject ${at(event)}: ${detail}`;
    }
    case "backtrack":
      return `Backtrack: remove the queen at ${at(event)}`;
    case "solution":
      return `Solution: ${event.board.map((c) => c + 1).join(" ")}`;
    case "done":
      return "Search complete: no further solutions";
    default:
      return `Unknown event ${event.event}`;
  }
}

/** Playback delay in ms for a speed setting 1 (slowest) .. 10 (fastest). */
export function speedToDelay(speed) {
  const s = Math.min(10, Math.max(1, Math.round(Number(speed) || 1)));
  return Math.round(1000 * Math.pow(0.6, s - 1));
}

/** Per-square display states.
 *  view = { size, board, marker, solution } where
 *    board    queens currently on the board (index = row)
 *    marker   last event {event, row, column} for try/place/reject/backtrack, else null
 *    solution true when `board` is a complete solution that was just reported
 *  Returns an array of size*size cells, row-major:
 *    { row, column, dark, classes: [...], glyph, label } */
export function cellStates({ size, board, marker, solution }) {
  const attacker =
    marker && marker.event === "reject" ? explainConflict(marker.column, marker.row, board) : null;
  const cells = [];
  for (let row = 0; row < size; row++) {
    for (let column = 0; column < size; column++) {
      const classes = [];
      let glyph = "";
      let label = `row ${row + 1}, column ${column + 1}`;
      if (board[row] === column) {
        classes.push("queen");
        glyph = "\u265B\uFE0E"; // text presentation, not emoji
        label += ", queen";
        if (solution) classes.push("solution");
        if (marker && marker.event === "place" && marker.row === row && marker.column === column) {
          classes.push("place");
          label += " just placed";
        }
      }
      const isMarker = marker && marker.row === row && marker.column === column;
      if (isMarker && marker.event === "try") {
        classes.push("try");
        glyph = "?";
        label += ", trying";
      } else if (isMarker && marker.event === "reject") {
        classes.push("reject");
        glyph = "✕";
        label += ", rejected";
      } else if (isMarker && marker.event === "backtrack") {
        classes.push("backtrack");
        glyph = "↩";
        label += ", queen removed";
      }
      if (attacker && attacker.row === row && board[row] === column) {
        classes.push("attacker");
        label += ", attacks the candidate";
      }
      cells.push({ row, column, dark: (row + column) % 2 === 1, classes, glyph, label });
    }
  }
  return cells;
}
