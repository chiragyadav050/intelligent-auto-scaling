"""Auth gates for dashboard write operations.

Two independent gates:

* ``require_dashboard_user`` — HTTP Basic, password verified against a
  Werkzeug-style hash in ``DASHBOARD_AUTH_PASSWORD_HASH``. Used for the
  HTML "Run now" button and any operator-driven endpoint.

* ``require_ingest_token`` — bearer token in ``Authorization`` header,
  compared via ``hmac.compare_digest`` against ``DASHBOARD_INGEST_TOKEN``.
  Used by CI to POST pre-collected pytest reports.

Both gates fail-closed in production: if ``APP_ENV=production`` and the
relevant secret is unset, the endpoint returns 503 instead of letting an
unauthenticated request through.

In development with no secrets configured, the gate is permissive so the
local "Run now" button just works. This mirrors how ``/load`` already runs
unauthenticated in dev.
"""

from __future__ import annotations

import hmac
from base64 import b64decode
from binascii import Error as BinasciiError
from functools import wraps
from typing import Callable

from flask import current_app, jsonify, request
from werkzeug.security import check_password_hash


def _is_production() -> bool:
    return str(current_app.config.get("ENV", "")).lower() == "production"


def _wants_json() -> bool:
    accept = request.headers.get("Accept", "")
    return "json" in accept or request.path.startswith("/dashboard/api")


def _unauthorised(message: str, status: int = 401):
    if _wants_json():
        resp = jsonify({"message": message})
    else:
        resp = current_app.response_class(message + "\n", mimetype="text/plain")
    resp.status_code = status
    if status == 401:
        resp.headers["WWW-Authenticate"] = 'Basic realm="dashboard"'
    return resp


def _decode_basic(header: str) -> tuple[str, str] | None:
    if not header.lower().startswith("basic "):
        return None
    try:
        raw = b64decode(header.split(" ", 1)[1].strip(), validate=True).decode("utf-8")
    except (BinasciiError, UnicodeDecodeError, ValueError):
        return None
    if ":" not in raw:
        return None
    user, _, password = raw.partition(":")
    return user, password


def require_dashboard_user(view: Callable) -> Callable:
    @wraps(view)
    def wrapper(*args, **kwargs):
        user_cfg = str(current_app.config.get("DASHBOARD_AUTH_USER", "") or "")
        hash_cfg = str(current_app.config.get("DASHBOARD_AUTH_PASSWORD_HASH", "") or "")

        if not user_cfg or not hash_cfg:
            if _is_production():
                return _unauthorised(
                    "dashboard auth not configured (set DASHBOARD_AUTH_USER and "
                    "DASHBOARD_AUTH_PASSWORD_HASH)",
                    status=503,
                )
            return view(*args, **kwargs)

        creds = _decode_basic(request.headers.get("Authorization", ""))
        if creds is None:
            return _unauthorised("authentication required")

        username, password = creds
        if not hmac.compare_digest(username, user_cfg):
            return _unauthorised("invalid credentials")
        try:
            if not check_password_hash(hash_cfg, password):
                return _unauthorised("invalid credentials")
        except (ValueError, TypeError):
            current_app.logger.error(
                "DASHBOARD_AUTH_PASSWORD_HASH is malformed; refusing all logins"
            )
            return _unauthorised("invalid credentials")
        return view(*args, **kwargs)

    return wrapper


def require_ingest_token(view: Callable) -> Callable:
    @wraps(view)
    def wrapper(*args, **kwargs):
        token_cfg = str(current_app.config.get("DASHBOARD_INGEST_TOKEN", "") or "")
        if not token_cfg:
            if _is_production():
                return _unauthorised(
                    "ingest token not configured", status=503
                )
            return view(*args, **kwargs)

        header = request.headers.get("Authorization", "")
        if not header.lower().startswith("bearer "):
            return _unauthorised("bearer token required", status=401)
        provided = header.split(" ", 1)[1].strip()
        if not hmac.compare_digest(provided, token_cfg):
            return _unauthorised("invalid token", status=403)
        return view(*args, **kwargs)

    return wrapper
