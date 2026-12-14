"""
bodymap/rules.py: the one rulebook for formulas, bands and goal judgement.

Used by the dataset generator (to label synthetic weeks), by the web app (to
compute values, verdicts, tips, streaks and week-over-week trends) and
mirrored in static/js/live.js for as-you-type feedback. Keeping one copy
means the models, the banner, the tips and the streaks can never disagree.

Formula sources (see docs/REFERENCES.md):
  BMI bands ............ WHO adult classification
  Body fat % ........... U.S. Navy circumference method (Hodgdon & Beckett 1984)
  Body-fat bands ....... American Council on Exercise categories
  Maintenance kcal ..... Mifflin-St Jeor (1990) x activity multiplier
  Weekly set volume .... Schoenfeld, Ogborn & Krieger (2017) dose-response
"""

import math

from bodymap import config

GOALS = tuple(config.BODY_GOALS.values())


def norm_goal(goal):
    goal = (goal or "maintain").lower()
    return goal if goal in GOALS else "maintain"


def band_for(value, cutoffs):
    """Index of the band `value` falls in, given ascending cutoffs."""
    return sum(value >= c for c in cutoffs)


# ---------------------------------------------------------------------------
# FORMULAS
# ---------------------------------------------------------------------------
def bmi(height_cm, weight_kg):
    if not height_cm or not weight_kg:
        return None
    return weight_kg / (height_cm / 100.0) ** 2


def navy_bodyfat(gender, height_cm, neck_cm, waist_cm, hip_cm=None):
    """U.S. Navy body-fat % (metric form), or None when inputs are missing/invalid."""
    try:
        if gender == "female":
            if not (height_cm and neck_cm and waist_cm and hip_cm):
                return None
            d = (
                1.29579
                - 0.35004 * math.log10(waist_cm + hip_cm - neck_cm)
                + 0.22100 * math.log10(height_cm)
            )
        else:
            if not (height_cm and neck_cm and waist_cm) or waist_cm <= neck_cm:
                return None
            d = 1.0324 - 0.19077 * math.log10(waist_cm - neck_cm) + 0.15456 * math.log10(height_cm)
        bf = 495.0 / d - 450.0
    except (ValueError, ZeroDivisionError):
        return None
    return bf if 2.0 <= bf <= 70.0 else None


def maintenance_kcal(gender, age, height_cm, weight_kg, activity_id):
    """Mifflin-St Jeor BMR x activity multiplier. 'other' uses the sex-neutral midpoint."""
    offset = {"male": 5, "female": -161}.get(gender, -78)
    bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age + offset
    return bmr * config.ACTIVITY_MULTIPLIERS.get(activity_id, 1.55)


def calorie_target(gender, age, height_cm, weight_kg, activity_id, goal):
    return (
        maintenance_kcal(gender, age, height_cm, weight_kg, activity_id)
        * config.GOAL_CALORIE_FACTOR[norm_goal(goal)]
    )


def bodyfat_cutoffs(gender):
    return config.BODYFAT_CUTOFFS["female" if gender == "female" else "male"]


def bmi_band(value):
    return band_for(value, config.BMI_CUTOFFS)


def bodyfat_band(value, gender):
    return band_for(value, bodyfat_cutoffs(gender))


def calorie_band(intake, target):
    ratio = intake / target
    return 0 if ratio < 0.9 else (2 if ratio > 1.1 else 1)


# ---------------------------------------------------------------------------
# TRAINING VOLUME. Each goal weights resistance vs cardio differently and
# needs a different weekly dose, so "Balanced" is goal-relative.
#   weight_resistance, low cutoff, high cutoff  (on the weighted ratio)
# ---------------------------------------------------------------------------
VOLUME_RULES = {
    "lose_fat": (0.6, 0.60, 1.50),
    "gain_muscle": (0.8, 0.75, 1.60),
    "maintain": (0.7, 0.50, 1.40),
    "improve_endurance": (0.4, 0.65, 1.70),
}


def group_ratios(group_totals):
    """{group: sets/baseline} for groups that have data (None = not logged)."""
    return {
        g: v / config.EXERCISE_GROUP_BASELINES[g] for g, v in group_totals.items() if v is not None
    }


def volume_score(group_totals, goal):
    """Goal-weighted volume ratio (1.0 = exactly the weekly baseline), or None."""
    ratios = group_ratios(group_totals)
    res = [ratios[g] for g in config.RESISTANCE_GROUPS if g in ratios]
    if not res and "Cardio" not in ratios:
        return None
    w, _, _ = VOLUME_RULES[norm_goal(goal)]
    r = sum(res) / len(res) if res else 0.0
    c = ratios.get("Cardio", 0.0)
    return w * r + (1 - w) * c


def exercise_band(group_totals, goal):
    score = volume_score(group_totals, goal)
    if score is None:
        return None
    _, low, high = VOLUME_RULES[norm_goal(goal)]
    return 0 if score < low else (2 if score > high else 1)


def archetype_for(bmi_value, bf_band, resistance_ratio, cardio_ratio):
    """Body archetype from the current body state (goal-independent)."""
    if bmi_value >= 30 or bf_band >= 4:
        return 0  # Obesity Risk
    if resistance_ratio >= 1.05 and bf_band <= 2 and bmi_value >= 23.5:
        return 1  # Buff / Muscular
    if cardio_ratio >= 1.15 and resistance_ratio < 0.85 and bf_band <= 2:
        return 4  # Endurance-Focused
    if bmi_value < 22 and bf_band <= 2:
        return 2  # Skinny Athlete
    return 3  # Average / Balanced


# ---------------------------------------------------------------------------
# OUTCOMES: is this label good, bad or neutral news for this goal?
# ---------------------------------------------------------------------------
def exercise_outcome(label, goal=None):
    return {"Balanced": "good", "Under-training": "bad", "Over-training": "bad"}.get(
        label, "neutral"
    )


def bmi_outcome(label, goal=None):
    goal = norm_goal(goal)
    if label == "Normal":
        return "good"
    if label == "Obese":
        return "bad"
    if label == "Overweight":
        return "neutral" if goal == "gain_muscle" else "bad"  # BMI can't tell muscle from fat
    if label == "Underweight":
        return {"gain_muscle": "good", "improve_endurance": "neutral"}.get(goal, "bad")
    return "neutral"


def bodyfat_outcome(label, goal=None):
    goal = norm_goal(goal)
    if label in ("Fitness", "Athletic"):
        return "good"
    if label == "Obese":
        return "bad"
    if label == "Average":
        return "neutral" if goal in ("gain_muscle", "improve_endurance") else "bad"
    return "neutral"  # Essential: very lean, a caution


def calorie_outcome(label, goal=None):
    """Labels are relative to the goal-adjusted target, so On-target is always good."""
    goal = norm_goal(goal)
    if label == "On-target":
        return "good"
    if label == "Over-eating":
        return "neutral" if goal in ("gain_muscle", "improve_endurance") else "bad"
    if label == "Under-eating":
        return "bad" if goal in ("gain_muscle", "improve_endurance") else "neutral"
    return "neutral"


GOAL_TARGET_ARCHETYPE = {
    "lose_fat": "Average / Balanced",
    "gain_muscle": "Buff / Muscular",
    "maintain": "Average / Balanced",
    "improve_endurance": "Endurance-Focused",
}
GOAL_ANTI_ARCHETYPE = {
    "lose_fat": "Obesity Risk",
    "gain_muscle": "Skinny Athlete",
    "maintain": "Obesity Risk",
    "improve_endurance": "Obesity Risk",
}


def archetype_outcome(archetype, goal=None):
    goal = norm_goal(goal)
    if archetype == GOAL_TARGET_ARCHETYPE[goal]:
        return "good"
    if archetype == GOAL_ANTI_ARCHETYPE[goal]:
        return "bad"
    return "neutral"


OUTCOME_SCORE = {"good": 1, "bad": -1, "neutral": 0}


def alignment_band(outcome_list):
    """0 Off track / 1 Mixed / 2 On track from a list of outcomes, or None if empty."""
    if not outcome_list:
        return None
    ratio = sum(OUTCOME_SCORE[o] for o in outcome_list) / len(outcome_list)
    return 2 if ratio >= 0.5 else (1 if ratio > -0.25 else 0)


# ---------------------------------------------------------------------------
# WEEK-OVER-WEEK TRENDS, judged against the goal that applied to the NEWER
# week. Returns "good" / "bad" / "neutral".
# ---------------------------------------------------------------------------
def trend_outcome(metric, delta, goal, context=None):
    goal = norm_goal(goal)
    context = context or {}
    if delta is None:
        return "neutral"
    if metric == "weight_kg":
        if goal == "lose_fat":
            return "good" if -1.2 <= delta <= -0.2 else ("bad" if delta > 0.2 else "neutral")
        if goal == "gain_muscle":
            return (
                "good"
                if 0.1 <= delta <= 0.6
                else ("bad" if delta < -0.3 or delta > 1.0 else "neutral")
            )
        return "good" if abs(delta) <= 0.5 else "neutral" if abs(delta) <= 1.0 else "bad"
    if metric == "bodyfat_pct":
        if goal == "gain_muscle":
            return "good" if delta <= 0 else ("bad" if delta > 1.0 else "neutral")
        return "good" if delta < -0.2 else ("bad" if delta > 0.3 else "neutral")
    if metric == "intake_gap_pct":  # |intake - target| as % of target, smaller is better
        return "good" if delta < -2 else ("bad" if delta > 2 else "neutral")
    if metric == "volume_score":
        band = context.get("band")
        if band == "Under-training":
            return "good" if delta > 0.05 else "bad" if delta < -0.05 else "neutral"
        if band == "Over-training":
            return "good" if delta < -0.05 else "bad" if delta > 0.05 else "neutral"
        return "good" if abs(delta) <= 0.15 else "neutral"
    return "neutral"


def badge_type(outcome):
    return {"good": "success", "bad": "warning", "neutral": "tip"}.get(outcome, "info")
