"""Authentication errors, all rendered in the shared JSON error envelope."""

from studio_db.errors import ApiError


def authentication_required():
    return ApiError(401, "authentication_required", "Sign in to continue.")


def invalid_credentials():
    # One message for unknown user, wrong password and disabled account.
    return ApiError(401, "invalid_credentials", "Username or password is incorrect.")


def csrf_failed():
    return ApiError(
        403, "csrf_failed", "The security token is missing or invalid. Reload and retry."
    )


def origin_not_allowed():
    return ApiError(403, "origin_not_allowed", "This request origin is not allowed.")


def rate_limited(retry_after):
    retry_after = max(1, int(retry_after))
    return ApiError(
        429,
        "rate_limited",
        f"Too many attempts. Try again in {retry_after} seconds.",
        headers={"Retry-After": str(retry_after)},
    )


def incorrect_password():
    return ApiError(
        400, "incorrect_password", "The current password is incorrect.",
        field="current_password",
    )
