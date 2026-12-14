"""Username rules: trimmed, 3-32 ASCII letters/digits/_/-, letter or digit first.

The *key* is the lower-cased form used for uniqueness and lookup. The key is
never an ownership key: records belong to the opaque user ID.
"""

import re

from studio_db.errors import invalid

_USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{2,31}")
USERNAME_RULES = (
    "Username must be 3-32 characters: ASCII letters, digits, underscores and "
    "hyphens, starting with a letter or digit."
)


def parse_username(raw):
    """Return ``(display, key)`` or ``None`` when the format is invalid."""
    if not isinstance(raw, str):
        return None
    display = raw.strip()
    if not _USERNAME.fullmatch(display):  # fullmatch: no trailing-newline slip
        return None
    return display, display.lower()


def require_username(raw):
    parsed = parse_username(raw)
    if parsed is None:
        raise invalid(USERNAME_RULES, field="username")
    return parsed
