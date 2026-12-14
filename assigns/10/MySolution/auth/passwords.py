"""Password policy and hashing.

Policy (NIST SP 800-63B style): length only, no composition rules.
* NFC-normalize first, then count Unicode code points: 15 <= n <= 256.
* Inputs longer than 256 code points are rejected *before* hashing.
* Control characters are rejected; spaces and any printable Unicode accepted.
* A blocklist of common and context-specific passwords is rejected.

Hashing: Argon2id through ``argon2-cffi`` (maintained library). The encoded
hash string carries the algorithm and its cost parameters, so verifiers can be
upgraded after a successful login (``needs_rehash``). Verification fails
closed: any malformed or unsupported verifier is simply "wrong password".
"""

import unicodedata
from functools import lru_cache
from pathlib import Path

from argon2 import PasswordHasher as _Argon2
from argon2.exceptions import InvalidHashError, VerificationError

from studio_db.errors import invalid

MIN_LENGTH = 15
MAX_LENGTH = 256
_BLOCKLIST_FILE = Path(__file__).with_name("blocklist.txt")
_CONTEXT_WORDS = ("lambdastudio", "cs413")


def normalize(password: str) -> str:
    """NFC normalization, applied before hashing *and* before verification."""
    return unicodedata.normalize("NFC", password)


def _canonical(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


@lru_cache(maxsize=1)
def _blocklist() -> frozenset:
    entries = set()
    for line in _BLOCKLIST_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            entries.add(_canonical(line))
    return frozenset(entries)


def _built_from_blocked_words(canon: str) -> bool:
    """True if ``canon`` is entirely blocklisted words and digits."""
    words = sorted((w for w in _blocklist() if not w.isdigit()), key=len)
    reachable = [True] + [False] * len(canon)
    for i in range(len(canon)):
        if not reachable[i]:
            continue
        if canon[i].isdigit():
            reachable[i + 1] = True
        for word in words:
            if canon.startswith(word, i):
                reachable[i + len(word)] = True
    return reachable[-1]


def _is_repetition(canon: str) -> bool:
    for size in range(1, 5):
        if len(canon) >= size * 4 and canon == canon[:size] * (len(canon) // size) + canon[: len(canon) % size]:
            return True
    return False


def check_policy(password, username_key=None):
    """Return the NFC-normalized password or raise a 400 ``ApiError``."""
    if not isinstance(password, str):
        raise invalid("password must be a string", field="password")
    if len(password) > MAX_LENGTH:  # before any normalization or hashing
        raise invalid(
            f"Password must be at most {MAX_LENGTH} characters.", field="password"
        )
    normalized = normalize(password)
    if len(normalized) > MAX_LENGTH:
        raise invalid(
            f"Password must be at most {MAX_LENGTH} characters.", field="password"
        )
    if len(normalized) < MIN_LENGTH:
        raise invalid(
            f"Password must be at least {MIN_LENGTH} characters. A few random "
            "words make a long, memorable password.",
            field="password",
        )
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in normalized):
        raise invalid(
            "Password must not contain control characters.", field="password"
        )
    canon = _canonical(normalized)
    reason = None
    if canon in _blocklist() or _built_from_blocked_words(canon):
        reason = "is a common password"
    elif _is_repetition(canon):
        reason = "is a repeated pattern"
    elif username_key and _canonical(username_key) in canon:
        reason = "contains your username"
    elif any(word in canon for word in _CONTEXT_WORDS):
        reason = "contains the name of this application"
    if reason:
        raise invalid(
            f"This password {reason}. Choose a longer, less predictable "
            "passphrase.",
            field="password",
        )
    return normalized


class PasswordHasher:
    def __init__(self, *, time_cost, memory_kib, parallelism):
        self._argon2 = _Argon2(
            time_cost=time_cost, memory_cost=memory_kib, parallelism=parallelism
        )  # argon2-cffi's default type is Argon2id

    def hash(self, normalized_password: str) -> str:
        return self._argon2.hash(normalized_password)

    def verify(self, stored: str, normalized_password: str) -> bool:
        """True only for a well-formed Argon2id verifier that matches."""
        if not isinstance(stored, str) or not stored.startswith("$argon2id$"):
            return False  # unsupported algorithm: fail closed
        try:
            return self._argon2.verify(stored, normalized_password)
        except (VerificationError, InvalidHashError):
            return False  # includes VerifyMismatch and malformed hashes
        except Exception:  # noqa: BLE001 - never let a verifier error pass
            return False

    def needs_rehash(self, stored: str) -> bool:
        try:
            return self._argon2.check_needs_rehash(stored)
        except Exception:  # noqa: BLE001
            return False
