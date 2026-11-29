"""Request validation: pure functions, no storage, no HTTP.

Each ``*_input`` function takes the decoded JSON body and returns a cleaned
dict (names trimmed, description defaulted) or raises ``ApiError`` (400).
"""

import re

from .errors import (
    DEFAULT_PAGE_SIZE,
    MAX_DESCRIPTION_CHARS,
    MAX_EXPECTED_VALUE_CHARS,
    MAX_NAME_CHARS,
    MAX_PAGE_SIZE,
    MAX_SOURCE_CHARS,
    invalid,
    precondition_required,
)

_IF_MATCH = re.compile(r'"([0-9]+)"')
_DIGITS = re.compile(r"[0-9]+")


def _check_fields(obj, required, optional, prefix=""):
    """Reject non-objects, unknown fields (first), then missing required ones."""
    where = prefix.rstrip(".") or "body"
    if not isinstance(obj, dict):
        raise invalid(f"{where} must be a JSON object", field=prefix.rstrip(".") or None)
    for key in obj:
        if key not in required and key not in optional:
            raise invalid(f"Unknown field: {prefix}{key}", field=f"{prefix}{key}")
    for key in required:
        if key not in obj:
            raise invalid(f"Missing required field: {prefix}{key}", field=f"{prefix}{key}")


def _string(obj, key, prefix=""):
    value = obj[key]
    if not isinstance(value, str):
        raise invalid(f"{prefix}{key} must be a string", field=f"{prefix}{key}")
    return value


def _name(obj):
    name = _string(obj, "name").strip()
    if not name:
        raise invalid("name must not be blank", field="name")
    if len(name) > MAX_NAME_CHARS:
        raise invalid(f"name must be at most {MAX_NAME_CHARS} characters", field="name")
    return name


def _source(obj):
    source = _string(obj, "source")
    if not source.strip():
        raise invalid("source must be a nonempty string", field="source")
    if len(source) > MAX_SOURCE_CHARS:
        raise invalid(
            f"source must be at most {MAX_SOURCE_CHARS} characters", field="source"
        )
    return source


def _description(obj):
    if "description" not in obj:
        return ""
    description = _string(obj, "description")
    if len(description) > MAX_DESCRIPTION_CHARS:
        raise invalid(
            f"description must be at most {MAX_DESCRIPTION_CHARS} characters",
            field="description",
        )
    return description


def expected_outcome(value):
    """Validate the tagged ``expected`` union and return a clean copy."""
    if not isinstance(value, dict):
        raise invalid("expected must be a JSON object", field="expected")
    kind = value.get("kind")
    if "kind" not in value:
        raise invalid("Missing required field: expected.kind", field="expected.kind")
    if kind == "value":
        _check_fields(value, ("kind", "value"), (), "expected.")
        text = _string(value, "value", "expected.")
        if len(text) > MAX_EXPECTED_VALUE_CHARS:
            raise invalid(
                f"expected.value must be at most {MAX_EXPECTED_VALUE_CHARS} characters",
                field="expected.value",
            )
        return {"kind": "value", "value": text}
    if kind == "error":
        _check_fields(value, ("kind", "category"), (), "expected.")
        category = value["category"]
        if category not in ("syntax", "type") or not isinstance(category, str):
            raise invalid(
                'expected.category must be "syntax" or "type"', field="expected.category"
            )
        return {"kind": "error", "category": category}
    raise invalid('expected.kind must be "value" or "error"', field="expected.kind")


def program_input(body):
    _check_fields(body, ("name", "source"), ("description",))
    return {
        "name": _name(body),
        "source": _source(body),
        "description": _description(body),
    }


def collection_input(body):
    _check_fields(body, ("name",), ("description",))
    return {"name": _name(body), "description": _description(body)}


def case_input(body):
    _check_fields(body, ("name", "source", "expected"), ("description",))
    return {
        "name": _name(body),
        "source": _source(body),
        "expected": expected_outcome(body["expected"]),
        "description": _description(body),
    }


def parse_limit(raw):
    """``raw`` is the query-string value or None."""
    if raw is None:
        return DEFAULT_PAGE_SIZE
    if not _DIGITS.fullmatch(raw) or not 1 <= int(raw) <= MAX_PAGE_SIZE:
        raise invalid(
            f"limit must be an integer between 1 and {MAX_PAGE_SIZE}", field="limit"
        )
    return int(raw)


def parse_if_match(raw):
    """Return the revision named by an ``If-Match`` header.

    ``None`` (header absent) is 428; anything that is not a quoted decimal
    integer is 400.
    """
    if raw is None:
        raise precondition_required()
    match = _IF_MATCH.fullmatch(raw.strip())
    if not match:
        raise invalid(
            'If-Match must be a quoted revision such as "3"', field="If-Match"
        )
    return int(match.group(1))
