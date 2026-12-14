"""Profile, goal, look & feel, and admin account management."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from bodymap import config
from bodymap.db import database as db
from bodymap.web import security, themes

bp = Blueprint("settings", __name__, url_prefix="/settings")


def _profile_fields(form):
    """Validated (name, age, gender, goal) from a form; raises ValueError with a readable message."""
    name = form.get("name", "").strip()[:60]
    age = config.parse_number(form.get("age"), "age")
    gender, goal = form.get("gender"), form.get("body_goal")
    if not name:
        raise ValueError("Enter a name or nickname.")
    if age is None:
        raise ValueError("Age must be between 10 and 100.")
    if gender not in config.GENDERS:
        raise ValueError("Choose a gender.")
    if goal not in config.GOAL_LABELS:
        raise ValueError("Choose a goal.")
    return name, int(age), gender, goal


@bp.get("")
@security.login_required
def settings():
    if session["role"] == "admin":
        return render_template(
            "settings.html",
            is_admin=True,
            members=db.list_users_full(),
            admins=db.list_admins(),
            site=db.get_appearance(),
        )
    uid = session["unique_id"]
    return render_template(
        "settings.html",
        is_admin=False,
        user=db.get_user(uid),
        prefs=db.get_preferences(uid) or {},
        goal_history=db.get_goal_history(uid),
    )


@bp.post("/profile")
@security.login_required
def update_profile():
    uid = (
        session["unique_id"]
        if session["role"] == "user"
        else request.form.get("unique_id", "").upper()
    )
    user = db.get_user(uid)
    if not user:
        flash("No member has that ID.", "error")
        return redirect(url_for("settings.settings"))
    try:
        name, age, gender, goal = _profile_fields(request.form)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("settings.settings"))
    db.update_profile(uid, name=name, age=age, gender=gender, body_goal=goal)
    if goal != user["body_goal"]:
        flash(
            f"Goal changed to “{config.GOAL_LABELS[goal]}”. Past reports keep the goal they were "
            "judged against; your next week will be compared with your previous values under the new goal.",
            "success",
        )
    else:
        flash("Profile saved.", "success")
    return redirect(
        request.form.get("back") == "admin"
        and url_for("settings.all_users")
        or url_for("settings.settings")
    )


@bp.post("/appearance")
@security.login_required
def appearance():
    mode, palette, size = (
        request.form.get("mode"),
        request.form.get("palette"),
        request.form.get("font_size"),
    )
    if mode not in themes.MODES or palette not in themes.PALETTES or size not in themes.FONT_SIZES:
        flash("Pick a valid theme.", "error")
        return redirect(url_for("settings.settings"))
    if session["role"] == "admin":
        db.update_appearance(mode, palette, size)
        flash("Default look saved for everyone who hasn't picked their own.", "success")
    elif request.form.get("reset"):
        db.update_preferences(
            session["unique_id"], reduce_motion=0, clear=["mode", "palette", "font_size"]
        )
        flash("Back to the site's default look.", "success")
    else:
        db.update_preferences(
            session["unique_id"],
            mode=mode,
            palette=palette,
            font_size=size,
            reduce_motion=1 if request.form.get("reduce_motion") else 0,
        )
        flash("Your theme is saved. It follows you on any device you log in from.", "success")
    return redirect(url_for("settings.settings") + "#look")


# ---------------------------------------------------------------------------
# admin
# ---------------------------------------------------------------------------
@bp.get("/members")
@security.admin_required
def all_users():
    return render_template("admin_members.html", members=db.list_users_full())


@bp.post("/admin/create-user")
@security.admin_required
def admin_create_user():
    try:
        name, age, gender, goal = _profile_fields(request.form)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(request.referrer or url_for("settings.settings"))
    password = request.form.get("password", "")
    generated = not password
    if generated:
        password = config.generate_password()
    else:
        ok, err = config.validate_password_policy(password)
        if not ok:
            flash(err, "error")
            return redirect(request.referrer or url_for("settings.settings"))
    uid = db.create_user(name, age, gender, goal, password, must_change=generated)
    msg = f"Created {name}. Member ID: {uid}"
    if generated:
        msg += f" · temporary password: {password} (they'll choose their own at first login)"
    flash(msg, "credential")
    if request.form.get("next") == "log":
        return redirect(url_for("main.log_week", member=uid))
    return redirect(url_for("settings.settings"))


@bp.post("/admin/create-admin")
@security.admin_required
def admin_create_admin():
    username = request.form.get("username", "").strip()[:40]
    password = request.form.get("password", "") or config.generate_password()
    ok, err = config.validate_password_policy(password)
    if not username or not ok:
        flash(err or "Choose a username.", "error")
    elif not db.create_admin(username, password, must_change=not request.form.get("password")):
        flash("That admin username is taken.", "error")
    else:
        extra = "" if request.form.get("password") else f" Temporary password: {password}"
        flash(f"Admin “{username}” created.{extra}", "credential")
    return redirect(url_for("settings.settings") + "#admins")


@bp.post("/admin/reset-password")
@security.admin_required
def admin_reset_password():
    """Admins don't need the member's old password. Leave the field blank to
    get a one-time temporary password the member must replace at next login."""
    uid = request.form.get("unique_id", "").strip().upper()
    user = db.get_user(uid)
    if not user:
        flash("No member has that ID.", "error")
        return redirect(url_for("settings.settings"))
    new = request.form.get("new_password", "")
    if new:
        ok, err = config.validate_password_policy(new)
        if not ok:
            flash(err, "error")
            return redirect(url_for("settings.settings"))
        db.set_user_password(uid, new, must_change=bool(request.form.get("must_change")))
        flash(f"Password updated for {user['name']} ({uid}).", "success")
    else:
        temp = config.generate_password()
        db.set_user_password(uid, temp, must_change=True)
        flash(
            f"Temporary password for {user['name']} ({uid}): {temp}. They'll pick a new one when they "
            "log in.",
            "credential",
        )
    return redirect(request.referrer or url_for("settings.settings"))


@bp.post("/admin/delete-user")
@security.admin_required
def admin_delete_user():
    uid = request.form.get("unique_id", "").strip().upper()
    if request.form.get("confirm_id", "").strip().upper() != uid:
        flash("Type the member ID exactly to confirm deletion.", "error")
    elif db.delete_user(uid):
        flash(f"Deleted member {uid} and all their data.", "success")
    else:
        flash("No member has that ID.", "error")
    return redirect(request.referrer or url_for("settings.settings"))
