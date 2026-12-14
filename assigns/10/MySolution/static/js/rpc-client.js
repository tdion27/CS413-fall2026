// LAMBDA3 JSON-RPC 2.0 client (Assign07 service at POST /rpc). Transport only.
// Test execution lives here, not in the database service.

import { NetworkError } from "./storage-adapter.js";

export class RpcFailure extends Error {
  constructor({ code, message, data }) {
    super(message);
    this.name = "RpcFailure";
    this.code = code;
    this.data = data;
  }
}

// Error codes of the LAMBDA3 service (RPC.md section 4).
export const SYNTAX_ERROR = -32010;
export const TYPE_ERROR = -32011;
export const TIMEOUT = -32012;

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
      throw new NetworkError("Cannot reach the LAMBDA3 service", cause);
    }
    if (!response.ok) {
      throw new NetworkError(`The LAMBDA3 service answered HTTP ${response.status}`);
    }
    let body;
    try {
      body = await response.json();
    } catch (cause) {
      throw new NetworkError("The LAMBDA3 service sent a response that is not JSON", cause);
    }
    if (!body || body.jsonrpc !== "2.0" || body.id !== id) {
      throw new NetworkError("The LAMBDA3 service sent an unexpected response");
    }
    if (body.error) throw new RpcFailure(body.error);
    return body.result;
  }

  return {
    health: () => call("service.health", {}),
    typecheck: (source) => call("lambda.typecheck", { source }),
    interpret: (source) => call("lambda.interpret", { source }),
  };
}
