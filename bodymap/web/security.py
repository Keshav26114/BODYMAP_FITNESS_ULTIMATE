"""CSRF protection, login throttling and access decorators."""

import secrets
import time
from functools import wraps

from flask import abort, flash, redirect, request, session, url_for


# --- CSRF: one token per session, required on every POST -------------------
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
        expected = session.get("_csrf", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, description="Your session expired. Reload the page and try again.")


# --- Login throttling --------------------------------------------------------
# shortcut: in-memory and per-process; move to the database or Redis if you
# run several server processes.
MAX_FAILURES, WINDOW_S = 10, 900
_FAILED = {}


def login_blocked():
    now = time.time()
    hits = [t for t in _FAILED.get(request.remote_addr, []) if now - t < WINDOW_S]
    _FAILED[request.remote_addr] = hits
    return len(hits) >= MAX_FAILURES


def record_failure():
    _FAILED.setdefault(request.remote_addr, []).append(time.time())


# --- Decorators --------------------------------------------------------------
def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if "role" not in session:
            flash("Please log in to continue.", "error")
            return redirect(url_for("main.home", login=1, next=request.full_path.rstrip("?")))
        return view(*a, **kw)

    return wrapped


def safe_next(default):
    """The form's `next` path if it stays on this site, else `default` (no open redirects)."""
    nxt = request.form.get("next", "")
    on_site = nxt.startswith("/") and not nxt.startswith(("//", "/\\"))
    return nxt if on_site else default


def admin_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if session.get("role") != "admin":
            flash("That page is for admins.", "error")
            return redirect(url_for("main.home"))
        return view(*a, **kw)

    return wrapped
