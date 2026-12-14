"""
JSON endpoints for the live analysis panel on the Log page.

POST /api/preview runs the real models on whatever is typed so far and
returns the results without saving anything. Requires login + CSRF header.
"""

from flask import Blueprint, jsonify, request, session

from bodymap import config, rules
from bodymap.db import database as db
from bodymap.web import security
from bodymap.web.services import inference, insights

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.post("/preview")
@security.login_required
def preview():
    uid = (
        session["unique_id"]
        if session["role"] == "user"
        else request.form.get("member", "").upper()
    )
    user = db.get_user(uid)
    if not user:
        return jsonify(error="unknown member"), 404
    tests = [t for t in request.form.getlist("tests") if t in config.BRANCHES]
    inputs = inference.parse_inputs(request.form, db.get_preferences(uid) or {})
    # Only run tests that have something to look at yet.
    ready = [t for t in tests if not _empty(t, inputs)]
    if not ready:
        return jsonify(results={}, verdict=None)
    try:
        results = inference.analyse(
            user, user["body_goal"], inputs, ready, request.form.get("used_inference") == "on"
        )
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 503
    run_like = {f"{k}_json": v for k, v in results.items()}
    goal = rules.norm_goal(user["body_goal"])
    return jsonify(
        results=results,
        verdict=insights.goal_verdict(run_like, goal),
        outcomes=insights.outcomes_for(run_like, goal),
        goal=goal,
    )


def _empty(test, inputs):
    return {
        "exercise": all(v is None for v in inputs["exercise"].values()),
        "bmi": not (inputs["height_cm"] or inputs["weight_kg"]),
        "bodyfat": not (inputs["neck_cm"] or inputs["waist_cm"]),
        "calories": not inputs["current_intake"],
    }[test]
