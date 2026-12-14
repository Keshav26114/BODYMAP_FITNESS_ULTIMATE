"""Save one logged week: run the models, store the run with its goal snapshot,
tick the day streak and remember the member's latest values.

Used by the Log page and by scripts/super_demo.py so both store weeks the same way.
"""

from datetime import timedelta

from bodymap import config
from bodymap.db import database as db
from bodymap.web.services import inference


def save_week(user, tests, inputs, fuse, week, test_date):
    """`week` = the Monday (date), `test_date` = the day it was logged. Returns run_id.
    Raises RuntimeError if the models aren't trained."""
    uid, goal = user["unique_id"], user["body_goal"]
    results = inference.analyse(user, goal, inputs, tests, fuse)

    ex_inputs = None
    if "exercise" in tests:
        raw = {k: v for k, v in inputs["exercise"].items() if v is not None}
        ex_inputs = {
            "raw": raw,
            "group_totals": results["exercise_result"]["group_totals"],
            "per_exercise": {
                config.EXERCISE_BY_ID[k[:-5]]["name"]: {
                    "sets": v,
                    "group": config.EXERCISE_BY_ID[k[:-5]]["group"],
                }
                for k, v in raw.items()
            },
        }
    activity = config.ACTIVITY_LEVELS[inputs["activity_level"]]
    run_id = db.insert_test_run(
        uid,
        goal=goal,
        tests_included=",".join(tests),
        used_inference=fuse and "fused_result" in results,
        week_start=week.isoformat(),
        week_end=(week + timedelta(days=6)).isoformat(),
        exercise_inputs_json=ex_inputs,
        bmi_height_cm=inputs["height_cm"] if "bmi" in tests else None,
        bmi_weight_kg=inputs["weight_kg"] if "bmi" in tests else None,
        bf_neck_cm=inputs["neck_cm"] if "bodyfat" in tests else None,
        bf_waist_cm=inputs["waist_cm"] if "bodyfat" in tests else None,
        bf_hip_cm=inputs["hip_cm"] if "bodyfat" in tests else None,
        cal_activity_level=activity if "calories" in tests else None,
        cal_current_intake=inputs["current_intake"] if "calories" in tests else None,
        **{f"{k}_json": v for k, v in results.items()},
    )
    db.checkin_streak(uid, test_date.isoformat())
    db.update_preferences(
        uid,
        avg_height_cm=inputs["height_cm"],
        avg_weight_kg=inputs["weight_kg"],
        avg_neck_cm=inputs["neck_cm"],
        avg_waist_cm=inputs["waist_cm"],
        avg_hip_cm=inputs["hip_cm"],
        avg_current_intake=inputs["current_intake"] if "calories" in tests else None,
        avg_activity_level=activity if "calories" in tests else None,
        avg_exercise_sets_total=sum(ex_inputs["group_totals"].values()) if ex_inputs else None,
    )
    return run_id
