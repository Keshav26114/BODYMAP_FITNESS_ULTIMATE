"""
bodymap/features.py: raw input dicts -> fixed-length feature vectors.

Each branch gets its raw measurements (z-scored with train-split stats, plus a
"missing" flag per nullable field), engineered features the old version
lacked (computed BMI, Navy body-fat %, intake/target ratio), the sex, and the
goal one-hot. Missing values are imputed with the train mean and flagged, so
the networks learn what "not measured" means instead of seeing a fake zero.
"""

import json
import math
import os

from bodymap import config, rules

STATS_FIELDS = [
    "height_cm",
    "weight_kg",
    "neck_cm",
    "waist_cm",
    "hip_cm",
    "current_intake",
    "age",
    "bmi",
    "navy_bf",
]


def goal_onehot(goal):
    vec = [0.0] * len(config.BODY_GOALS)
    vec[config.GOAL_IDS[rules.norm_goal(goal)]] = 1.0
    return vec


def _sex(gender):
    return [1.0 if gender == "male" else 0.0, 1.0 if gender == "female" else 0.0]


def _z(value, field, stats):
    s = stats["numeric"][field]
    if value is None:
        return [0.0, 1.0]
    return [(float(value) - s["mean"]) / max(s["std"], 1e-6), 0.0]


def _mean(field, stats):
    return stats["numeric"][field]["mean"]


def load_impute_stats(path=None):
    with open(path or config.IMPUTE_STATS_PATH, encoding="utf-8") as f:
        return json.load(f)


def save_impute_stats(stats, path=None):
    path = path or config.IMPUTE_STATS_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)


# ---------------------------------------------------------------------------
# EXERCISE: accepts per-exercise "<id>_sets" keys (web form) or
# pre-aggregated "group_<group>_sets" keys (dataset rows).
# ---------------------------------------------------------------------------
def group_totals(raw):
    totals = {}
    for g in config.EXERCISE_GROUPS:
        agg = raw.get(f"group_{g.lower()}_sets")
        if agg is not None:
            totals[g] = float(agg)
            continue
        vals = [raw.get(f"{e['id']}_sets") for e in config.EXERCISES if e["group"] == g]
        vals = [float(v) for v in vals if v is not None]
        totals[g] = sum(vals) if vals else None
    return totals


def exercise_vector(raw, stats, goal):
    totals = group_totals(raw)
    vec = []
    for g in config.EXERCISE_GROUPS:
        v = totals[g]
        vec += (
            [0.0, 1.0] if v is None else [math.log1p(v / config.EXERCISE_GROUP_BASELINES[g]), 0.0]
        )
    present = sum(v is not None for v in totals.values()) / len(totals)
    return vec + [present] + goal_onehot(goal)


def bmi_vector(raw, stats, goal):
    h, w = raw.get("height_cm"), raw.get("weight_kg")
    return (
        _z(h, "height_cm", stats)
        + _z(w, "weight_kg", stats)
        + _z(raw.get("age"), "age", stats)[:1]
        + _sex(raw.get("gender"))
        + _z(rules.bmi(h, w), "bmi", stats)
        + goal_onehot(goal)
    )


def bodyfat_vector(raw, stats, goal):
    g = raw.get("gender")
    nb = rules.navy_bodyfat(
        g, raw.get("height_cm"), raw.get("neck_cm"), raw.get("waist_cm"), raw.get("hip_cm")
    )
    return (
        _z(raw.get("neck_cm"), "neck_cm", stats)
        + _z(raw.get("waist_cm"), "waist_cm", stats)
        + _z(raw.get("hip_cm"), "hip_cm", stats)
        + _z(raw.get("height_cm"), "height_cm", stats)
        + _sex(g)
        + _z(nb, "navy_bf", stats)
        + goal_onehot(goal)
    )


def calorie_vector(raw, stats, goal):
    level = raw.get("activity_level")
    onehot = [1.0 if level == i else 0.0 for i in range(len(config.ACTIVITY_LEVELS))]
    intake = raw.get("current_intake")
    w = raw.get("weight_kg") or _mean("weight_kg", stats)
    h = raw.get("height_cm") or _mean("height_cm", stats)
    age = raw.get("age") or _mean("age", stats)
    if intake is not None:
        target = rules.calorie_target(
            raw.get("gender"), age, h, w, level if level is not None else 2, goal
        )
        ratio = [math.log(intake / max(target, 500.0)) * 5.0, 0.0]
    else:
        ratio = [0.0, 1.0]
    return (
        onehot
        + _z(intake, "current_intake", stats)
        + _z(raw.get("weight_kg"), "weight_kg", stats)
        + _z(raw.get("height_cm"), "height_cm", stats)
        + _z(raw.get("age"), "age", stats)[:1]
        + _sex(raw.get("gender"))
        + ratio
        + goal_onehot(goal)
    )


BUILDERS = {
    "exercise": exercise_vector,
    "bmi": bmi_vector,
    "bodyfat": bodyfat_vector,
    "calories": calorie_vector,
}


def input_dim(branch):
    """Vector length for a branch, computed from a dummy input."""
    stats = {"numeric": {f: {"mean": 1.0, "std": 1.0} for f in STATS_FIELDS}}
    return len(BUILDERS[branch]({}, stats, "maintain"))
