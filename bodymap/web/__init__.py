"""
bodymap/web: the Flask app.

    from bodymap.web import create_app
    app = create_app()
"""

import os
from datetime import date

from flask import Flask, g, redirect, render_template, request, session, url_for

from bodymap import config
from bodymap.db import database as db
from bodymap.web import security, themes


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=config.SECRET_KEY,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_HTTPONLY=True,
        MAX_CONTENT_LENGTH=256 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    from bodymap.web.routes import api, auth, main, settings

    for bp in (auth.bp, main.bp, settings.bp, api.bp):
        app.register_blueprint(bp)

    app.jinja_env.globals.update(
        EXERCISES=config.EXERCISES,
        EXERCISE_GROUPS=config.EXERCISE_GROUPS,
        BODY_GOALS=config.BODY_GOALS,
        GOAL_LABELS=config.GOAL_LABELS,
        ACTIVITY_LEVELS=config.ACTIVITY_LEVELS,
        ARCHETYPES=config.ARCHETYPES,
        GROUP_BASELINES=config.EXERCISE_GROUP_BASELINES,
        PALETTES=themes.PALETTES,
        TEST_LABELS=config.TEST_LABELS,
        csrf_token=security.csrf_token,
    )
    app.before_request(security.check_csrf)

    @app.before_request
    def force_password_change():
        """Accounts flagged must_change_password can only reach the change form."""
        if session.get("must_change") and request.endpoint not in (
            "auth.change_password",
            "auth.logout",
            "static",
        ):
            return redirect(url_for("auth.change_password"))

    @app.context_processor
    def inject():
        role = session.get("role")
        ctx = {
            "auth_role": role,
            "auth_name": None,
            "auth_unique_id": session.get("unique_id"),
            "auth_admin_username": session.get("admin_username"),
            "streak_info": None,
        }
        prefs = None
        if role == "user":
            if "user" not in g:
                g.user = db.get_user(session["unique_id"])
            ctx["auth_name"] = g.user["name"] if g.user else None
            prefs = db.get_preferences(session["unique_id"])
            ctx["streak_info"] = db.get_current_streak(session["unique_id"])
        if role is None:
            ctx["default_admin_pending"] = db.default_admin_pending()
        ctx["theme"] = themes.resolve(db.get_appearance(), prefs)
        ctx["today"] = date.today()
        return ctx

    @app.template_filter("fmt_date")
    def fmt_date(iso):
        try:
            return date.fromisoformat(str(iso)[:10]).strftime("%d %b %Y").lstrip("0")
        except (TypeError, ValueError):
            return iso or ""

    @app.template_filter("fmt_week")
    def fmt_week(start):
        try:
            a = date.fromisoformat(start)
        except (TypeError, ValueError):
            return "No week set"
        b = date.fromordinal(a.toordinal() + 6)
        if a.month == b.month:
            return f"{a.day}–{b.day} {b:%b %Y}"
        return f"{a.day} {a:%b} – {b.day} {b:%b %Y}"

    @app.template_filter("goal_label")
    def goal_label(goal):
        return config.GOAL_LABELS.get(goal, (goal or "").replace("_", " ").capitalize())

    for code in (400, 403, 404, 500):
        app.register_error_handler(
            code, lambda e, c=code: (render_template("error.html", code=c, error=e), c)
        )
    return app


def main():
    app = create_app()
    app.run(
        host=os.environ.get("BODYMAP_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", 5000)),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
