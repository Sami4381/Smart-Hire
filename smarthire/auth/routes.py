"""FR-01 user management: register, log in, log out, password reset, account deletion (NFR-03)."""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for

from ..db import execute, get_db, query, utcnow
from ..security import (
    APPLICANT,
    ROLES,
    hash_password,
    limiter,
    login_required,
    login_user,
    safe_next,
    verify_password,
)
from ..services import email as email_service
from ..services.storage import delete_resume_files_for_user

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
BLANK_REGISTER = {"full_name": "", "email": "", "role": APPLICANT}


def _auth_page(mode: str, email: str = "", form: dict | None = None, status: int = 200):
    """Login and registration share one page; `mode` decides which panel shows first."""
    return render_template("auth/auth.html", mode=mode, email=email,
                           form=form or BLANK_REGISTER), status


def _validate_password(password: str, confirm: str) -> str | None:
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if len(password) > 128:
        return "Password is too long."
    if password != confirm:
        return "Passwords do not match."
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("index"))
    form = dict(BLANK_REGISTER)
    if request.method == "POST":
        form = {
            "full_name": request.form.get("full_name", "").strip(),
            "email": request.form.get("email", "").strip().lower(),
            "role": request.form.get("role", APPLICANT),
        }
        password = request.form.get("password", "")
        error = None
        if len(form["full_name"]) < 2:
            error = "Please enter your full name."
        elif not EMAIL_RE.match(form["email"]):
            error = "Please enter a valid email address."
        elif form["role"] not in ROLES:
            error = "Please choose Recruiter or Applicant."
        else:
            error = _validate_password(password, request.form.get("confirm_password", ""))
        if error is None and query("SELECT 1 FROM users WHERE email = ?", (form["email"],), one=True):
            error = "An account with this email already exists."
        if error is None:
            user_id = execute(
                "INSERT INTO users (full_name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                (form["full_name"][:150], form["email"], hash_password(password), form["role"], utcnow()),
            )
            login_user(query("SELECT * FROM users WHERE user_id = ?", (user_id,), one=True))
            flash(f"Welcome to SmartHire, {form['full_name']}!", "success")
            return redirect(url_for("index"))
        flash(error, "danger")
    return _auth_page("register", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("index"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        key = f"login:{request.remote_addr}"
        if not limiter.hit(key, current_app.config["LOGIN_ATTEMPTS_PER_MINUTE"]):
            flash("Too many login attempts. Please wait a minute and try again.", "danger")
            return _auth_page("login", email=email, status=429)
        user = query("SELECT * FROM users WHERE email = ?", (email,), one=True)
        if user is None or not verify_password(user["password_hash"], password):
            flash("Incorrect email or password.", "danger")
        elif not user["is_active"]:
            flash("This account is disabled.", "danger")
        else:
            login_user(user)
            flash(f"Welcome back, {user['full_name']}.", "success")
            return redirect(safe_next(request.args.get("next"), url_for("index")))
    return _auth_page("login", email=email)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


def _token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    dev_link = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        if not limiter.hit(f"forgot:{request.remote_addr}", current_app.config["LOGIN_ATTEMPTS_PER_MINUTE"]):
            flash("Too many requests. Please wait a minute.", "danger")
            return render_template("auth/forgot.html"), 429
        user = query("SELECT * FROM users WHERE email = ? AND is_active = 1", (email,), one=True)
        if user is not None:
            raw = secrets.token_urlsafe(32)
            expires = datetime.now(timezone.utc) + timedelta(minutes=current_app.config["PASSWORD_RESET_MINUTES"])
            execute("DELETE FROM password_reset_tokens WHERE user_id = ?", (user["user_id"],), commit=False)
            execute(
                "INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (user["user_id"], _token_hash(raw), expires.isoformat(timespec="seconds"), utcnow()),
            )
            link = f"{current_app.config['APP_URL']}{url_for('auth.reset_password', token=raw)}"
            email_service.notify_password_reset(user, link)
            # Only in local development with email switched off: show the link on screen.
            # Never in production, otherwise anyone could reset anyone's password.
            if current_app.config["ENVIRONMENT"] == "development" and not current_app.config["EMAIL_ENABLED"]:
                dev_link = link
        flash("If that email is registered, a reset link has been sent.", "info")
    return render_template("auth/forgot.html", dev_link=dev_link)


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    record = query("SELECT * FROM password_reset_tokens WHERE token_hash = ?", (_token_hash(token),), one=True)
    valid = (
        record is not None
        and record["used_at"] is None
        and datetime.fromisoformat(record["expires_at"]) > datetime.now(timezone.utc)
    )
    if not valid:
        flash("This reset link is invalid or has expired. Please request a new one.", "danger")
        return redirect(url_for("auth.forgot_password"))
    if request.method == "POST":
        password = request.form.get("password", "")
        error = _validate_password(password, request.form.get("confirm_password", ""))
        if error:
            flash(error, "danger")
        else:
            execute("UPDATE users SET password_hash = ? WHERE user_id = ?",
                    (hash_password(password), record["user_id"]), commit=False)
            execute("UPDATE password_reset_tokens SET used_at = ? WHERE token_id = ?", (utcnow(), record["token_id"]))
            flash("Your password has been changed. Please log in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/reset.html", token=token)


@bp.route("/account", methods=["GET", "POST"])
@login_required
def account():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        if len(full_name) < 2:
            flash("Please enter your full name.", "danger")
        else:
            execute("UPDATE users SET full_name = ? WHERE user_id = ?", (full_name[:150], g.user["user_id"]))
            flash("Profile updated.", "success")
            return redirect(url_for("auth.account"))
    return render_template("auth/account.html")


@bp.route("/account/delete", methods=["POST"])
@login_required
def delete_account():
    """NFR-03: remove the account, its resumes (files too) and its applications."""
    if not verify_password(g.user["password_hash"], request.form.get("password", "")):
        flash("Password is incorrect; your account was not deleted.", "danger")
        return redirect(url_for("auth.account"))
    user_id = g.user["user_id"]
    delete_resume_files_for_user(user_id)
    get_db().execute("DELETE FROM users WHERE user_id = ?", (user_id,))
    get_db().commit()
    session.clear()
    flash("Your account and all your data have been deleted.", "info")
    return redirect(url_for("auth.login"))
