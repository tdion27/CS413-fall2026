"""CSRF tokens (synchronizer-style, HMAC-based, no state to store).

Two contexts, both validated by the server and never confused with the
session identifier:

* anonymous (before sign-in): an HttpOnly cookie holds a random nonce; the
  token returned in the JSON body is ``"<timestamp>.<HMAC(nonce, timestamp)>"``.
  A request must present the cookie *and* the matching token header (signed
  double-submit). Tokens expire after ``anonymous_ttl`` seconds.
* session-bound (after sign-in): the token is HMAC(secret, session-ID-hash).
  Rotating the session at sign-in or password change therefore invalidates
  every token from the previous context.

The HMAC key is the process secret (``STUDIO_SECRET_KEY``), never persisted.
"""

import base64
import hashlib
import hmac
import secrets


def _mac(secret: bytes, message: str) -> str:
    digest = hmac.new(secret, message.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


class CsrfManager:
    def __init__(self, secret: bytes, clock, anonymous_ttl: int):
        self._secret = secret
        self._clock = clock
        self._ttl = anonymous_ttl

    # anonymous context
    def new_anonymous(self):
        """Return ``(nonce_for_cookie, token_for_body)``."""
        nonce = secrets.token_urlsafe(24)
        ts = int(self._clock())
        return nonce, f"{ts}.{_mac(self._secret, f'anon|{nonce}|{ts}')}"

    def verify_anonymous(self, nonce, token) -> bool:
        if not nonce or not token or len(token) > 200:
            return False
        stamp, _, mac = token.partition(".")
        if not stamp.isdigit() or not mac:
            return False
        age = int(self._clock()) - int(stamp)
        if age < 0 or age > self._ttl:
            return False
        return hmac.compare_digest(mac, _mac(self._secret, f"anon|{nonce}|{stamp}"))

    # session-bound context
    def session_token(self, session_hash: str) -> str:
        return _mac(self._secret, f"session|{session_hash}")

    def verify_session(self, session_hash, token) -> bool:
        if not token or len(token) > 200:
            return False
        return hmac.compare_digest(token, self.session_token(session_hash))
