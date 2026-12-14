"""Log in / log out and the password-change screens."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from bodymap import config
from bodymap.db import database as db
from bodymap.web import security

bp = Blueprint("auth", __name__)


def _start_session(**values):
    csrf = session.get("_csrf")
    session.clear()
    session.update(values)
    if csrf:
        session["_csrf"] = csrf


@bp.post("/login/user")
def login_user():
    if security.login_blocked():
        flash("Too many failed attempts. Try again in 15 minutes.", "error")
        return redirect(url_for("main.home", login="user"))
    uid = request.form.get("unique_id", "").strip().upper()
    user = db.verify_user(uid, request.form.get("password", ""))
    if user is None:
        security.record_failure()
        flash("That member ID and password don't match.", "error")
        return redirect(url_for("main.home", login="user"))
    _start_session(
        role="user", unique_id=user["unique_id"], must_change=bool(user["must_change_password"])
    )
    if user["must_change_password"]:
        flash("Your password was reset. Choose a new one to continue.", "success")
        return redirect(url_for("auth.change_password"))
    flash(f"Welcome back, {user['name']}.", "success")
    return redirect(security.safe_next(url_for("main.dashboard")))


@bp.post("/login/admin")
def login_admin():
    if security.login_blocked():
        flash("Too many failed attempts. Try again in 15 minutes.", "error")
        return redirect(url_for("main.home", login="admin"))
    admin = db.verify_admin(
        request.form.get("username", "").strip(), request.form.get("password", "")
    )
    if admin is None:
        security.record_failure()
        flash("Incorrect admin username or password.", "error")
        return redirect(url_for("main.home", login="admin"))
    _start_session(
        role="admin",
        admin_username=admin["username"],
        must_change=bool(admin["must_change_password"]),
    )
    if admin["must_change_password"]:
        flash("You're using the default admin password. Set your own to continue.", "success")
        return redirect(url_for("auth.change_password"))
    flash(f"Signed in as admin {admin['username']}.", "success")
    return redirect(security.safe_next(url_for("main.dashboard")))


@bp.post("/logout")
def logout():
    session.clear()
    flash("You're logged out.", "success")
    return redirect(url_for("main.home"))


@bp.route("/account/password", methods=["GET", "POST"])
@security.login_required
def change_password():
    """Change your own password (members and admins). Forced when must_change is set."""
    forced = bool(session.get("must_change"))
    if request.method == "GET":
        return render_template("password.html", forced=forced)
    current, new, confirm = (
        request.form.get(k, "")
        for k in ("current_password", "new_password", "confirm_new_password")
    )
    is_admin = session["role"] == "admin"
    ok = (
        db.verify_admin(session["admin_username"], current)
        if is_admin
        else db.verify_user(session["unique_id"], current)
    )
    error = None
    if not ok:
        error = "Your current password is incorrect."
    elif new != confirm:
        error = "The two new passwords don't match."
    elif new == current:
        error = "Choose a password different from the current one."
    else:
        good, error = config.validate_password_policy(new)
        error = None if good else error
    if error:
        flash(error, "error")
        return render_template("password.html", forced=forced), 400
    if is_admin:
        db.set_admin_password(session["admin_username"], new)
    else:
        db.set_user_password(session["unique_id"], new)
    session.pop("must_change", None)
    flash("Password updated.", "success")
    return redirect(url_for("main.dashboard") if forced else url_for("settings.settings"))
