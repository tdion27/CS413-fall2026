// Storage adapter: the ONLY module that knows routes, headers, ETags and
// pagination of the database REST API. The rest of the studio calls plain
// methods and handles two error types:
//   NetworkError - could not talk to the service (down, offline, bad reply)
//   ApiError     - the service answered with the documented error envelope
//
// Records are returned as the plain JSON objects of API.md. Every record has
// a `revision`; the adapter sends it as `If-Match` when a method is given one.

export class NetworkError extends Error {
  constructor(message, cause) {
    super(message);
    this.name = "NetworkError";
    this.cause = cause;
  }
}

export class ApiError extends Error {
  constructor({ status, code, message, field, current_revision }) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.field = field ?? null;
    this.currentRevision = current_revision ?? null;
  }
  get isConflict() {
    return this.code === "revision_conflict";
  }
  get isNotFound() {
    return this.status === 404;
  }
}

const PAGE_SIZE = 100;

export function createStorage({ baseUrl = "/api/v1", fetchImpl } = {}) {
  async function request(method, path, { body, revision } = {}) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (revision !== undefined) headers["If-Match"] = `"${revision}"`;
    const doFetch = fetchImpl ?? globalThis.fetch.bind(globalThis);
    let response;
    try {
      response = await doFetch(baseUrl + path, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (cause) {
      throw new NetworkError("Cannot reach the database service", cause);
    }
    if (response.status === 204) return null;
    let payload;
    try {
      payload = await response.json();
    } catch (cause) {
      throw new NetworkError(
        `The database service sent a response that is not JSON (HTTP ${response.status})`,
        cause,
      );
    }
    if (!response.ok) {
      const err = payload && payload.error;
      throw new ApiError({
        status: response.status,
        code: (err && err.code) || "unknown_error",
        message: (err && err.message) || `The service answered HTTP ${response.status}`,
        field: err && err.field,
        current_revision: err && err.current_revision,
      });
    }
    return payload;
  }

  // Follow the cursor chain of one snapshot so the result is consistent.
  async function listAll(path) {
    const items = [];
    let cursor = null;
    do {
      const query = `?limit=${PAGE_SIZE}` + (cursor ? `&cursor=${encodeURIComponent(cursor)}` : "");
      const page = await request("GET", path + query);
      items.push(...page.items);
      cursor = page.next_cursor;
    } while (cursor);
    return items;
  }

  const enc = encodeURIComponent;

  return {
    health: () => request("GET", "/health"),

    listPrograms: () => listAll("/programs"),
    createProgram: async (fields) => (await request("POST", "/programs", { body: fields })).program,
    getProgram: async (id) => (await request("GET", `/programs/${enc(id)}`)).program,
    updateProgram: async (id, revision, fields) =>
      (await request("PUT", `/programs/${enc(id)}`, { body: fields, revision })).program,
    deleteProgram: async (id, revision) => {
      await request("DELETE", `/programs/${enc(id)}`, { revision });
    },

    listCollections: () => listAll("/collections"),
    createCollection: async (fields) =>
      (await request("POST", "/collections", { body: fields })).collection,
    getCollection: async (id) => (await request("GET", `/collections/${enc(id)}`)).collection,
    updateCollection: async (id, revision, fields) =>
      (await request("PUT", `/collections/${enc(id)}`, { body: fields, revision })).collection,
    deleteCollection: async (id, revision) => {
      await request("DELETE", `/collections/${enc(id)}`, { revision });
    },

    // Case mutations use the parent collection's revision and return the
    // updated collection.
    addCase: async (collectionId, revision, fields) =>
      (await request("POST", `/collections/${enc(collectionId)}/cases`, { body: fields, revision }))
        .collection,
    updateCase: async (collectionId, caseId, revision, fields) =>
      (
        await request("PUT", `/collections/${enc(collectionId)}/cases/${enc(caseId)}`, {
          body: fields,
          revision,
        })
      ).collection,
    deleteCase: async (collectionId, caseId, revision) =>
      (await request("DELETE", `/collections/${enc(collectionId)}/cases/${enc(caseId)}`, { revision }))
        .collection,
  };
}
