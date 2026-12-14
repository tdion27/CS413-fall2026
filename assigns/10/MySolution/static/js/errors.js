// Error types shared by the storage and authentication adapters.
//   NetworkError - could not talk to the service (down, offline, bad reply)
//   ApiError     - the service answered with the documented error envelope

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
