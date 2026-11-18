// Transport only: JSON-RPC 2.0 over POST /rpc. Knows nothing about the board,
// playback, or the DOM. Failures are reported as one of two error types so the
// UI can tell "could not talk to the server" from "the server said no".

export class NetworkError extends Error {
  constructor(message, cause) {
    super(message);
    this.name = "NetworkError";
    this.cause = cause;
  }
}

export class RpcFailure extends Error {
  constructor({ code, message, data }) {
    super(message);
    this.name = "RpcFailure";
    this.code = code;
    this.data = data;
  }
}

export const UNKNOWN_STREAM = -32020;
export const TOO_MANY_STREAMS = -32021;

export function createRpcClient({ url = "/rpc", fetchImpl } = {}) {
  let nextId = 1;

  async function call(method, params) {
    const id = nextId++;
    const doFetch = fetchImpl ?? globalThis.fetch.bind(globalThis);
    let response;
    try {
      response = await doFetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ jsonrpc: "2.0", method, params, id }),
      });
    } catch (cause) {
      throw new NetworkError("Cannot reach the server", cause);
    }
    if (!response.ok) {
      throw new NetworkError(`The server answered HTTP ${response.status}`);
    }
    let body;
    try {
      body = await response.json();
    } catch (cause) {
      throw new NetworkError("The server sent a response that is not JSON", cause);
    }
    if (!body || body.jsonrpc !== "2.0" || body.id !== id) {
      throw new NetworkError("The server sent an unexpected response");
    }
    if (body.error) throw new RpcFailure(body.error);
    return body.result;
  }

  return {
    health: () => call("service.health", {}),
    open: (size) => call("queens.open", { size }),
    next: (streamId, limit) => call("queens.next", { stream_id: streamId, limit }),
    close: (streamId) => call("queens.close", { stream_id: streamId }),
  };
}
