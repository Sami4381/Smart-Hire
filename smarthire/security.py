"""Authentication helpers, role guards, CSRF protection and login rate limiting (NFR-02)."""

import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import abort, current_app, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import query

RECRUITER = "Recruiter"
APPLICANT = "Applicant"
ROLES = (RECRUITER, APPLICANT)


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    # Werkzeug's scrypt/pbkdf2 hash includes a random salt (NFR-02: salted hashes).
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    if len(password) > 256:
        return False
    return check_password_hash(password_hash, password)


# ---------------------------------------------------------------- session user
def load_logged_in_user() -> None:
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        user = query("SELECT * FROM users WHERE user_id = ? AND is_active = 1", (user_id,), one=True)
        if user is None:
            session.clear()
        else:
            g.user = user


def login_user(user) -> None:
    session.clear()
    session.permanent = True
    session["user_id"] = user["user_id"]
    session["csrf_token"] = secrets.token_urlsafe(32)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def role_required(role: str):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] != role:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


recruiter_required = role_required(RECRUITER)
applicant_required = role_required(APPLICANT)


def safe_next(target: str | None, fallback: str) -> str:
    """Only follow local paths, so a crafted "next" value cannot send users to another site."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return fallback


# ---------------------------------------------------------------- CSRF
def csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def csrf_protect() -> None:
    if not current_app.config.get("CSRF_ENABLED", True):
        return
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRFToken", "")
    expected = session.get("csrf_token", "")
    if not expected or not hmac.compare_digest(sent, expected):
        abort(400, description="The form expired. Please reload the page and try again.")


# ---------------------------------------------------------------- rate limiting
class RateLimiter:
    """Small in-memory sliding-window limiter, enough for one web worker."""

    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: float = 60.0) -> bool:
        """Record an attempt; return False when the key is over the limit."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()
