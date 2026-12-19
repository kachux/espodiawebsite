import hmac
import secrets
import time
from collections import defaultdict
from functools import wraps
from typing import Callable

from flask import jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db, get_setting, set_setting

# Simple in-memory rate limiter for password attempts per client IP.
_MAX_ATTEMPTS = 8
_WINDOW_SECONDS = 300
_failed_attempts: dict[str, list[float]] = defaultdict(list)


def _client_key() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or request.remote_addr or "unknown"


def _prune_attempts(key: str) -> list[float]:
    now = time.time()
    recent = [ts for ts in _failed_attempts[key] if now - ts < _WINDOW_SECONDS]
    _failed_attempts[key] = recent
    return recent


def is_rate_limited() -> bool:
    return len(_prune_attempts(_client_key())) >= _MAX_ATTEMPTS


def record_failed_attempt() -> None:
    _failed_attempts[_client_key()].append(time.time())


def clear_failed_attempts() -> None:
    _failed_attempts.pop(_client_key(), None)


def get_session_version() -> str:
    return get_setting("session_version", "1")


def get_or_create_csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def verify_csrf_token() -> bool:
    expected = session.get("csrf_token")
    provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    if not expected or not provided:
        return False
    return hmac.compare_digest(str(expected), str(provided))


def is_admin_authenticated() -> bool:
    if not session.get("is_admin"):
        return False
    stored_version = get_session_version()
    return hmac.compare_digest(
        str(session.get("session_version", "")), str(stored_version)
    )


def verify_admin_password(password: str) -> bool:
    if not password:
        return False
    password_hash = get_setting("password_hash", "")
    if not password_hash:
        return False
    return check_password_hash(password_hash, password)


def login_admin_session() -> str:
    session.clear()
    session.permanent = True
    session["is_admin"] = True
    session["session_version"] = get_session_version()
    session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def logout_admin_session() -> None:
    session.clear()


def change_admin_password(current_password: str, new_password: str) -> tuple[bool, str]:
    if not verify_admin_password(current_password):
        return False, "Current password is incorrect."
    if len(new_password) < 6:
        return False, "New password must be at least 6 characters long."
    if len(new_password) > 128:
        return False, "New password must be 128 characters or fewer."
    if hmac.compare_digest(current_password, new_password):
        return False, "New password must be different from the current password."

    new_hash = generate_password_hash(new_password, method="scrypt")
    try:
        current_ver = int(get_session_version())
    except ValueError:
        current_ver = 1
    next_ver = str(current_ver + 1)

    db = get_db()
    set_setting("password_hash", new_hash)
    set_setting("session_version", next_ver)
    db.commit()

    # Keep the active admin logged in on the new session version while invalidating all others.
    session["session_version"] = next_ver
    session["csrf_token"] = secrets.token_urlsafe(32)
    return True, "Password updated successfully. Previous password is no longer valid."


def admin_page_required(view: Callable) -> Callable:
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not is_admin_authenticated():
            return redirect(url_for("admin_login_page"))
        return view(*args, **kwargs)

    return wrapped


def admin_api_required(view: Callable) -> Callable:
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not is_admin_authenticated():
            return jsonify({"error": "Authentication required."}), 401
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not verify_csrf_token():
                return jsonify({"error": "Invalid or missing security token. Please refresh."}), 403
        return view(*args, **kwargs)

    return wrapped


# ---------------------------------------------------------------------------
# TEAM CAPTAIN REGISTRATION AUTH (strictly isolated from admin auth)
# ---------------------------------------------------------------------------


def find_team_by_password(password: str):
    if not password:
        return None
    rows = get_db().execute(
        "SELECT id, name, short_code, reg_password_hash FROM teams WHERE reg_password_hash != ''"
    ).fetchall()
    for row in rows:
        if check_password_hash(row["reg_password_hash"], password):
            return {"id": row["id"], "name": row["name"], "short_code": row["short_code"] or ""}
    return None


def login_team_session(team: dict) -> str:
    # Keep admin session keys untouched if the same browser has an admin tab open
    session["team_reg_id"] = int(team["id"])
    session["team_csrf_token"] = secrets.token_urlsafe(32)
    session.permanent = True
    return session["team_csrf_token"]


def logout_team_session() -> None:
    session.pop("team_reg_id", None)
    session.pop("team_csrf_token", None)


def get_or_create_team_csrf() -> str:
    token = session.get("team_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["team_csrf_token"] = token
    return token


def verify_team_csrf() -> bool:
    expected = session.get("team_csrf_token")
    provided = request.headers.get("X-Team-CSRF-Token")
    if not expected or not provided:
        return False
    return hmac.compare_digest(str(expected), str(provided))


def get_authenticated_team():
    tid = session.get("team_reg_id")
    if not tid:
        return None
    row = get_db().execute(
        "SELECT id, name, short_code FROM teams WHERE id = ?", (int(tid),)
    ).fetchone()
    if not row:
        return None
    return {"id": row["id"], "name": row["name"], "short_code": row["short_code"] or ""}


def team_page_required(view: Callable) -> Callable:
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not get_authenticated_team():
            return redirect(url_for("team_login_page"))
        return view(*args, **kwargs)

    return wrapped


def team_api_required(view: Callable) -> Callable:
    @wraps(view)
    def wrapped(*args, **kwargs):
        team = get_authenticated_team()
        if not team:
            return jsonify({"error": "Team login required."}), 401
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not verify_team_csrf():
                return jsonify({"error": "Invalid or missing security token. Please refresh."}), 403
        return view(team, *args, **kwargs)

    return wrapped
