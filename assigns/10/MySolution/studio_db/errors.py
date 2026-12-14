"""API errors and the documented limits.

``ApiError`` carries everything the HTTP layer needs to build the error
envelope ``{"error": {"code", "message", "field"?, "current_revision"?}}``.
Business and validation code raise it; only the HTTP layer renders it.
"""

# Limits (documented in API.md section 6).
MAX_BODY_BYTES = 1024 * 1024
MAX_NAME_CHARS = 200
MAX_SOURCE_CHARS = 100_000
MAX_DESCRIPTION_CHARS = 2_000
MAX_EXPECTED_VALUE_CHARS = 100_000
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100
MAX_CASES_PER_COLLECTION = 200
MAX_PROGRAMS = 1_000
MAX_COLLECTIONS = 200
MAX_SNAPSHOTS = 32


class ApiError(Exception):
    def __init__(
        self, status, code, message, *, field=None, current_revision=None, headers=None
    ):
        super().__init__(message)
        self.headers = headers or {}
        self.status = status
        self.code = code
        self.message = message
        self.field = field
        self.current_revision = current_revision

    def to_body(self):
        err = {"code": self.code, "message": self.message}
        if self.field is not None:
            err["field"] = self.field
        if self.current_revision is not None:
            err["current_revision"] = self.current_revision
        return {"error": err}


def invalid(message, field=None):
    return ApiError(400, "invalid_request", message, field=field)


def not_found(message="Record not found"):
    return ApiError(404, "record_not_found", message)


def duplicate_name(message):
    return ApiError(409, "duplicate_name", message, field="name")


def revision_conflict(current_revision, what):
    return ApiError(
        409,
        "revision_conflict",
        f"The {what} was changed by another request; reload it and retry.",
        current_revision=current_revision,
    )


def capacity_limit(message):
    return ApiError(409, "capacity_limit", message)


def precondition_required():
    return ApiError(
        428,
        "precondition_required",
        "If-Match header with the current revision is required",
    )
