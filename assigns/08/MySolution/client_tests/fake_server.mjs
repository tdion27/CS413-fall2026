// A scripted stand-in for the JSON-RPC service, used as `fetchImpl`.
// It serves a canned event list through open/next/close exactly like the real
// service (limit respected, `done` true on the response holding the final
// event), records every request, and can inject failures.

/** Independent JS model of the search trace, same event order as the solver. */
export function generateTrace(size) {
  const events = [];
  const attacks = (column, row, board) =>
    board.some((c, r) => c === column || Math.abs(c - column) === Math.abs(r - row));
  function search(board) {
    const row = board.length;
    if (row === size) {
      events.push({ event: "solution", board: [...board] });
      return;
    }
    for (let column = 0; column < size; column++) {
      events.push({ event: "try", column, row, board: [...board] });
      if (attacks(column, row, board)) {
        events.push({ event: "reject", column, row, board: [...board] });
      } else {
        const next = [...board, column];
        events.push({ event: "place", column, row, board: next });
        search(next);
        events.push({ event: "backtrack", column, row, board: [...board] });
      }
    }
  }
  search([]);
  events.push({ event: "done" });
  return events;
}

export function createFakeServer({ events, size = 4 } = {}) {
  const trace = events ?? generateTrace(size);
  const streams = new Map();
  const server = {
    requests: [],        // [{method, params}]
    failures: [],        // queue of {method, kind}; consumed in order
    holds: [],           // queue of {method, release: Promise}
    count(method) { return this.requests.filter((r) => r.method === method).length; },
    failNext(method, kind = "network") { this.failures.push({ method, kind }); },
    /** Make the next call of `method` wait until the returned function is called. */
    holdNext(method) {
      let release;
      const gate = new Promise((resolve) => { release = resolve; });
      this.holds.push({ method, gate });
      return release;
    },
    openStreams() { return [...streams.keys()]; },
  };
  let nextStream = 1;

  const ok = (id, result) => jsonResponse(200, { jsonrpc: "2.0", id, result });
  const rpcError = (id, code, message, data) =>
    jsonResponse(200, { jsonrpc: "2.0", id, error: { code, message, data } });

  server.fetch = async (url, init) => {
    const request = JSON.parse(init.body);
    const { method, params, id } = request;
    server.requests.push({ method, params });

    const holdIndex = server.holds.findIndex((h) => h.method === method);
    if (holdIndex >= 0) {
      const [hold] = server.holds.splice(holdIndex, 1);
      await hold.gate;
    }
    const failIndex = server.failures.findIndex((f) => f.method === method);
    if (failIndex >= 0) {
      const [{ kind }] = server.failures.splice(failIndex, 1);
      if (kind === "network") throw new TypeError("fetch failed");
      if (kind === "http500") return jsonResponse(500, { httpError: "boom" });
      if (kind === "notjson") return { ok: true, status: 200, json: async () => { throw new SyntaxError("x"); } };
      if (kind === "unknown-stream") return rpcError(id, -32020, "Unknown, closed, or expired stream", params);
      if (kind === "too-many") return rpcError(id, -32021, "Too many open streams", { max_streams: 64 });
      if (kind === "internal") return rpcError(id, -32603, "Internal error");
    }

    switch (method) {
      case "queens.open": {
        const streamId = `stream-${nextStream++}`;
        streams.set(streamId, { position: 0, size: params.size });
        return ok(id, { stream_id: streamId, size: params.size });
      }
      case "queens.next": {
        const stream = streams.get(params.stream_id);
        if (!stream) return rpcError(id, -32020, "Unknown, closed, or expired stream", { stream_id: params.stream_id });
        const batch = trace.slice(stream.position, stream.position + params.limit);
        stream.position += batch.length;
        return ok(id, { events: batch, done: stream.position >= trace.length });
      }
      case "queens.close": {
        if (!streams.delete(params.stream_id)) {
          return rpcError(id, -32020, "Unknown, closed, or expired stream", { stream_id: params.stream_id });
        }
        return ok(id, { closed: true });
      }
      default:
        return rpcError(id, -32601, "Method not found", { method });
    }
  };
  return server;
}

function jsonResponse(status, body) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
}

export const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

/** Wait (yielding to the event loop) until predicate() is truthy. */
export async function until(predicate, what = "condition", tries = 500) {
  for (let i = 0; i < tries; i++) {
    if (predicate()) return;
    await tick();
  }
  throw new Error(`timed out waiting for ${what}`);
}
