"""Flask glue for the authentication layer.

Everything under ``/api/v1`` is **denied by default**: a request must either
match the explicit public table below or carry a valid session. CSRF and
Origin checks run in the same guard, before any handler, body parsing or
database access.
"""

from flask import Response, g, request

from studio_db.errors import ApiError, invalid
from studio_db.http_util import decode_json_body, json_response

from . import errors

PREFIX = "/api/v1"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# (method, path) -> protection
#   "open"  : no session, no CSRF (read-only, no side effects)
#   "csrf0" : pre-authentication; Origin + anonymous CSRF context required
PUBLIC_ROUTES = {
    ("GET", f"{PREFIX}/health"): "open",
    ("GET", f"{PREFIX}/auth/csrf"): "open",
    ("POST", f"{PREFIX}/auth/register"): "csrf0",
    ("POST", f"{PREFIX}/auth/login"): "csrf0",
}

CSRF_HEADER = "X-CSRF-Token"


def _no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def install(app, auth):
    cfg = auth.config

    def set_session_cookie(response, session_id):
        response.set_cookie(
            cfg.session_cookie, session_id, httponly=True, secure=cfg.secure_cookies,
            samesite="Lax", path="/",
        )

    def clear_cookie(response, name):
        response.set_cookie(
            name, "", expires=0, max_age=0, httponly=True, secure=cfg.secure_cookies,
            samesite="Lax", path="/",
        )

    def check_origin(required):
        origin = request.headers.get("Origin")
        if origin is None:
            if required:
                raise errors.origin_not_allowed()
            return
        if origin not in cfg.origins:  # exact match; "null" never matches
            raise errors.origin_not_allowed()

    # ---- the guard -----------------------------------------------------

    @app.before_request
    def guard():
        path = request.path
        if not (path == PREFIX or path.startswith(PREFIX + "/")):
            return None  # studio assets and /rpc: public, no ambient authority
        unsafe = request.method not in SAFE_METHODS
        protection = PUBLIC_ROUTES.get((request.method, path))
        if protection == "open":
            check_origin(required=False)
            return None
        if protection == "csrf0":
            check_origin(required=True)
            token = request.headers.get(CSRF_HEADER)
            if auth.csrf.verify_anonymous(request.cookies.get(cfg.csrf_cookie), token):
                return None
            # A browser that still holds a live session (e.g. signing in as
            # someone else) bootstraps with its session-bound token instead.
            session = auth.authenticate(request.cookies.get(cfg.session_cookie))
            if session is not None and auth.csrf.verify_session(session.session_hash, token):
                return None
            raise errors.csrf_failed()
        # Everything else needs a live session.
        session = auth.authenticate(request.cookies.get(cfg.session_cookie))
        if session is None:
            raise errors.authentication_required()
        g.session = session
        g.user_id = session.user_id  # the only source of ownership
        if unsafe:
            check_origin(required=True)
            if not auth.csrf.verify_session(
                session.session_hash, request.headers.get(CSRF_HEADER)
            ):
                raise errors.csrf_failed()
        return None

    @app.after_request
    def headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.path.startswith(PREFIX + "/auth/"):
            _no_store(response)
        return response

    # ---- routes ----------------------------------------------------------

    def ip():
        return request.remote_addr

    def body_object(*fields):
        body = decode_json_body()
        if not isinstance(body, dict):
            raise invalid("body must be a JSON object")
        for key in body:
            if key not in fields:
                raise invalid(f"Unknown field: {key}", field=key)
        for key in fields:
            if key not in body:
                raise invalid(f"Missing required field: {key}", field=key)
        return body

    @app.get(f"{PREFIX}/auth/csrf")
    def csrf_bootstrap():
        session = auth.authenticate(request.cookies.get(cfg.session_cookie))
        if session is not None:
            return json_response(
                {"csrf_token": auth.csrf_token_for(session), "authenticated": True}
            )
        nonce, token = auth.csrf.new_anonymous()
        response = json_response({"csrf_token": token, "authenticated": False})
        response.set_cookie(
            cfg.csrf_cookie, nonce, httponly=True, secure=cfg.secure_cookies,
            samesite="Lax", path="/", max_age=cfg.csrf_anonymous_ttl,
        )
        return response

    @app.post(f"{PREFIX}/auth/register")
    def register():
        body = body_object("username", "password")
        auth.register(body["username"], body["password"], ip())
        return json_response(
            {
                "status": "accepted",
                "message": (
                    "Registration received. If the username is available the "
                    "account now exists; sign in to continue. If sign-in fails, "
                    "the username may already be taken: choose another."
                ),
            },
            202,
        )

    @app.post(f"{PREFIX}/auth/login")
    def login():
        body = body_object("username", "password")
        result = auth.login(
            body["username"], body["password"], ip(),
            request.cookies.get(cfg.session_cookie),
        )
        response = json_response(
            {
                "user": {"id": result.user_id, "username": result.username},
                "csrf_token": result.csrf_token,
            }
        )
        set_session_cookie(response, result.session_id)
        clear_cookie(response, cfg.csrf_cookie)
        return response

    @app.post(f"{PREFIX}/auth/logout")
    def logout():
        auth.logout(g.session)
        response = Response(status=204)
        clear_cookie(response, cfg.session_cookie)
        return response

    @app.get(f"{PREFIX}/auth/me")
    def me():
        return json_response({"user": {"id": g.session.user_id, "username": g.session.username}})

    @app.put(f"{PREFIX}/auth/password")
    def change_password():
        body = body_object("current_password", "new_password")
        result = auth.change_password(
            g.session, body["current_password"], body["new_password"], ip()
        )
        response = json_response({"csrf_token": result.csrf_token})
        set_session_cookie(response, result.session_id)
        return response
