"""Home, dashboard, logging a week, results (+ PDF), history and the about page."""

import json
import os
from datetime import date, timedelta

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from bodymap import config, rules
from bodymap.db import database as db
from bodymap.web import security, themes
from bodymap.web.services import charts, inference, insights, pdf, streaks
from bodymap.web.services import weeks as week_store

bp = Blueprint("main", __name__)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _member_for_request(param="member"):
    """Members always act on themselves; admins pick a member by ID."""
    if session.get("role") == "user":
        return db.get_user(session["unique_id"])
    uid = (request.values.get(param) or "").strip().upper()
    return db.get_user(uid) if uid else None


def _theme_for(unique_id):
    return themes.resolve(db.get_appearance(), db.get_preferences(unique_id) if unique_id else None)


def _parse_date(value):
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _monday(d):
    return d - timedelta(days=d.weekday())


def _autofill_weeks(unique_id):
    """Previous weeks' inputs for the "copy a previous week" picker."""
    out = []
    for w in db.get_weeks_for_user(unique_id):
        entry = {
            "week_start": w["week_start"],
            "week_end": w["week_end"],
            "tests_included": (w.get("tests_included") or "").split(","),
        }
        raw = (w.get("exercise_inputs_json") or {}).get("raw")
        if raw:
            entry["exercise"] = raw
        for col in (
            "bmi_height_cm",
            "bmi_weight_kg",
            "bf_neck_cm",
            "bf_waist_cm",
            "bf_hip_cm",
            "cal_activity_level",
            "cal_current_intake",
        ):
            if w.get(col) is not None:
                entry[col] = w[col]
        out.append(entry)
    return out


def _report(run, user):
    """Everything a result page / PDF needs, judged against the run's own goal."""
    goal = rules.norm_goal(run.get("goal") or user["body_goal"])
    previous = db.get_previous_run(run["unique_id"], run.get("week_start"))
    return {
        "goal": goal,
        "verdict": insights.goal_verdict(run, goal),
        "insights": insights.generate_insights(user, run, goal),
        "trends": insights.trends(run, previous, goal),
        "previous": previous,
        "outcomes": insights.outcomes_for(run, goal),
    }


def _charts(run, user, theme):
    pal = charts.palette(theme)
    out = {}
    e, b, f, c, p = (
        run.get(k)
        for k in (
            "exercise_result_json",
            "bmi_result_json",
            "bodyfat_result_json",
            "calorie_result_json",
            "fused_result_json",
        )
    )
    if e:
        out["exercise"] = charts.png(
            charts.draw_exercise, (6.4, 3.4), pal, e.get("group_scores", {})
        )
    if b and b.get("bmi_value"):
        out["bmi"] = charts.png(
            charts.draw_gauge,
            (6.4, 1.25),
            pal,
            b["bmi_value"],
            14,
            42,
            config.BMI_CUTOFFS,
            list(config.BMI_BANDS.values()),
        )
    if f and f.get("bodyfat_value") is not None:
        out["bodyfat"] = charts.png(
            charts.draw_gauge,
            (6.4, 1.25),
            pal,
            f["bodyfat_value"],
            2,
            45,
            rules.bodyfat_cutoffs(user["gender"]),
            list(config.BODYFAT_BANDS.values()),
            unit="%",
        )
    if c:
        out["calories"] = charts.png(
            charts.draw_calories,
            (4.8, 3.0),
            pal,
            c.get("current_intake"),
            c["maintenance_intake"],
            c["target_intake"],
        )
    if p:
        out["profile"] = charts.png(
            charts.draw_profile_map,
            (4.6, 4.4),
            pal,
            p.get("embedding_2d"),
            p.get("archetype_label"),
        )
    return out


# ---------------------------------------------------------------------------
# pages
# ---------------------------------------------------------------------------
@bp.get("/")
def home():
    return render_template("home.html", login_tab=request.args.get("login"))


@bp.get("/dashboard")
@security.login_required
def dashboard():
    if session["role"] == "admin":
        members = db.list_users_full()
        return render_template(
            "dashboard_admin.html",
            members=members,
            total_weeks=sum(m["run_count"] for m in members),
        )
    user = db.get_user(session["unique_id"])
    weeks = db.get_weeks_for_user(user["unique_id"])
    latest = weeks[0] if weeks else None
    report = _report(latest, user) if latest else None
    trend_chart = (
        charts.png(
            charts.draw_history,
            (6.4, 2.6),
            charts.palette(_theme_for(user["unique_id"])),
            weeks[:12],
        )
        if len(weeks) >= 2
        else None
    )
    return render_template(
        "dashboard.html",
        user=user,
        weeks=weeks,
        latest=latest,
        report=report,
        weekly_streaks=streaks.compute_weekly_streaks(user, weeks),
        trend_chart=trend_chart,
        this_week_logged=bool(latest and latest["week_start"] == _monday(date.today()).isoformat()),
    )


@bp.get("/log")
@security.login_required
def log_week():
    user = _member_for_request()
    if session["role"] == "admin" and request.args.get("member") and not user:
        flash("No member has that ID.", "error")
    ctx = {
        "users": db.list_users() if session["role"] == "admin" else None,
        "user": user,
        "models_ready": inference.models_ready(),
    }
    if user:
        ctx.update(
            prefs=db.get_preferences(user["unique_id"]) or {},
            weeks_autofill=_autofill_weeks(user["unique_id"]),
            logged_weeks=[w["week_start"] for w in db.get_weeks_for_user(user["unique_id"])],
        )
    return render_template("log.html", **ctx)


def _required_missing(tests, inputs, gender):
    """Human message for a ticked test that has nothing usable, else None."""
    if "exercise" in tests and all(v is None for v in inputs["exercise"].values()):
        return "Enter at least one exercise, or untick Exercise."
    if "bmi" in tests and not (inputs["height_cm"] and inputs["weight_kg"]):
        return "BMI needs both height and weight."
    if "bodyfat" in tests and not (inputs["neck_cm"] and inputs["waist_cm"]):
        return "Body fat needs at least neck and waist measurements."
    if "bodyfat" in tests and gender == "female" and not inputs["hip_cm"]:
        return "Body fat for women also needs a hip measurement."
    if "calories" in tests and not inputs["current_intake"]:
        return "Calories needs your average daily intake."
    return None


@bp.post("/log")
@security.login_required
def submit_week():
    user = _member_for_request()
    if user is None:
        flash("Pick a member first.", "error")
        return redirect(url_for("main.log_week"))
    uid = user["unique_id"]
    back = redirect(url_for("main.log_week", member=uid if session["role"] == "admin" else None))
    tests = [t for t in request.form.getlist("tests") if t in config.BRANCHES]
    if not tests:
        flash("Tick at least one test.", "error")
        return back
    prefs = db.get_preferences(uid) or {}
    inputs = inference.parse_inputs(request.form, prefs)
    problem = _required_missing(tests, inputs, user["gender"])
    if problem:
        flash(problem, "error")
        return back
    today = date.today()
    week = _parse_date(request.form.get("week_start"))
    if not week or week.weekday() != 0 or week > today:
        week = _monday(today)
    test_date = _parse_date(request.form.get("test_date"))
    if not test_date or abs((test_date - today).days) > 1:
        test_date = today
    try:
        run_id = week_store.save_week(
            user, tests, inputs, request.form.get("used_inference") == "on", week, test_date
        )
    except RuntimeError as exc:
        flash(str(exc), "error")
        return back
    return redirect(url_for("main.result", run_id=run_id, new=1))


def _load_run(run_id):
    run = db.get_run(run_id)
    if run is None:
        abort(404, description="That report doesn't exist.")
    if session["role"] == "user" and run["unique_id"] != session["unique_id"]:
        abort(403, description="You can only see your own reports.")
    return run, db.get_user(run["unique_id"])


@bp.get("/result/<int:run_id>")
@security.login_required
def result(run_id):
    run, user = _load_run(run_id)
    report = _report(run, user)
    theme = _theme_for(user["unique_id"])
    return render_template(
        "result.html",
        run=run,
        user=user,
        charts=_charts(run, user, theme),
        **report,
        weekly_streaks=streaks.compute_weekly_streaks(
            user, db.get_weeks_for_user(user["unique_id"])
        ),
        goal_changed=report["goal"] != user["body_goal"],
        is_new=request.args.get("new"),
    )


@bp.get("/result/<int:run_id>.pdf")
@security.login_required
def result_pdf(run_id):
    run, user = _load_run(run_id)
    report = _report(run, user)
    data = pdf.build_report(
        user,
        run,
        report["goal"],
        report["verdict"],
        report["insights"],
        report["trends"],
        _theme_for(user["unique_id"]),
    )
    name = f"bodymap-fitness-ultimate-{user['unique_id']}-{run.get('week_start') or run_id}.pdf"
    return Response(
        data,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@bp.get("/history")
@security.login_required
def history():
    user = _member_for_request()
    ctx = {"users": db.list_users() if session["role"] == "admin" else None, "user": user}
    if user:
        uid = user["unique_id"]
        weeks = db.get_weeks_for_user(uid)
        rows = []
        for run in db.get_runs_for_user(uid):
            goal = run.get("goal") or user["body_goal"]
            rows.append({"run": run, "goal": goal, "verdict": insights.goal_verdict(run, goal)})
        ctx.update(
            rows=rows,
            weekly_streaks=streaks.compute_weekly_streaks(user, weeks),
            goal_history=db.get_goal_history(uid),
            trend_chart=charts.png(
                charts.draw_history, (7.2, 2.8), charts.palette(_theme_for(uid)), weeks[:16]
            )
            if len(weeks) >= 2
            else None,
        )
    return render_template("history.html", **ctx)


@bp.get("/about")
def about():
    metrics = None
    if os.path.exists(config.METRICS_PATH):
        with open(config.METRICS_PATH, encoding="utf-8") as f:
            metrics = json.load(f)
    return render_template("about.html", metrics=metrics)
