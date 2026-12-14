"""
bodymap/web/services/insights.py: goal verdict, coaching tips and
week-over-week trends for a result page.

Everything is judged against `goal`, the goal stored on that run. Changing
your goal later does not rewrite old reports; the next week you log is the
first one judged against the new goal, and its trends compare against your
previous values.
"""

from bodymap import config, rules

GOAL_PHRASE = {
    "lose_fat": "lose fat",
    "gain_muscle": "gain muscle",
    "maintain": "maintain your current physique",
    "improve_endurance": "improve your endurance",
}

_LAG_TIPS = {
    "Shoulder": "Add Overhead Press and Lateral Raises: 3-4 sets each, twice a week.",
    "Chest": "Bench Press twice a week; incline and fly work fill in the upper and outer chest.",
    "Triceps": "Triceps are two thirds of the arm. Add Pushdowns or Dips to your next push day.",
    "Biceps": "Hammer and Barbell Curls 2-3 times a week cover both heads.",
    "Abs": "Add Plank holds and Hanging Leg Raises; core work recovers fast, so train it often.",
    "Quads": "Squats and Leg Press are the base: 3-4 sets each, at least twice a week.",
    "Hamstrings": "Romanian Deadlifts and Leg Curls protect the knees and balance your quads.",
    "Calves": "Calves respond to high reps (15-20) and frequency: three times a week.",
    "Cardio": "Cardio supports recovery and heart health. Aim for 2-3 sessions a week.",
}
_HIGH_TIPS = {
    "Shoulder": "Include rear-delt work so the front of the shoulder doesn't take all the load.",
    "Chest": "Heavy pressing loads the shoulder joint. Leave 48 hours between chest sessions.",
    "Triceps": "Triceps also work in every press, so count that volume too.",
    "Biceps": "Make sure elbows and forearms get rest days.",
    "Abs": "Watch that the lower back isn't taking the strain.",
    "Quads": "Look after your knees and balance with hamstring work.",
    "Hamstrings": "Warm up well and sleep enough; posterior-chain overload is a common injury.",
    "Calves": "Usually fine, but watch the Achilles tendon.",
    "Cardio": "Very high cardio can blunt muscle gain. Eat enough protein and sleep.",
}
_ARCHETYPE_TIPS = {
    "Obesity Risk": "Sustainable fat loss: high protein, daily walks and progressive strength training.",
    "Buff / Muscular": "Strong base. Keep an eye on cardiovascular fitness too; it matters long-term.",
    "Skinny Athlete": "Great engine. A couple of compound lifts a week protects joints and bone.",
    "Average / Balanced": "Solid foundation. Try 4-week blocks alternating strength and conditioning.",
    "Endurance-Focused": "Excellent aerobic base. Two strength sessions a week prevent muscle loss with age.",
}


def outcomes_for(run_like, goal):
    """{metric: outcome} for each result present."""
    out = {}
    if run_like.get("exercise_result_json"):
        out["exercise"] = rules.exercise_outcome(run_like["exercise_result_json"]["label"], goal)
    if run_like.get("bmi_result_json"):
        out["bmi"] = rules.bmi_outcome(run_like["bmi_result_json"]["label"], goal)
    if run_like.get("bodyfat_result_json"):
        out["bodyfat"] = rules.bodyfat_outcome(run_like["bodyfat_result_json"]["label"], goal)
    if run_like.get("calorie_result_json"):
        out["calories"] = rules.calorie_outcome(run_like["calorie_result_json"]["label"], goal)
    if run_like.get("fused_result_json"):
        out["profile"] = rules.archetype_outcome(run_like["fused_result_json"]["archetype"], goal)
    return out


def goal_verdict(run_like, goal):
    goal = rules.norm_goal(goal)
    phrase = GOAL_PHRASE[goal]
    outs = list(outcomes_for(run_like, goal).values())
    band = rules.alignment_band(outs)
    if band is None:
        return {
            "status": "neutral",
            "message": f"Log a test to see whether you're on track to {phrase}.",
        }
    good = sum(o == "good" for o in outs)
    status = {2: "good", 1: "mixed", 0: "poor"}[band]
    message = {
        "good": f"This week lines up with your goal to {phrase}.",
        "mixed": f"A mixed week for your goal to {phrase}: some areas are on track, others need work.",
        "poor": f"This week works against your goal to {phrase}. The coaching notes say where.",
    }[status]
    return {"status": status, "message": message, "score": f"{good} of {len(outs)} on track"}


# ---------------------------------------------------------------------------
# WEEK-OVER-WEEK TRENDS
# ---------------------------------------------------------------------------
def _metrics(run):
    m = {}
    b, f, c, e = (
        run.get(k) or {}
        for k in (
            "bmi_result_json",
            "bodyfat_result_json",
            "calorie_result_json",
            "exercise_result_json",
        )
    )
    if b.get("weight_kg"):
        m["weight_kg"] = b["weight_kg"]
    if f.get("bodyfat_value") is not None:
        m["bodyfat_pct"] = f["bodyfat_value"]
    if c.get("current_intake") and c.get("target_intake"):
        m["intake_gap_pct"] = (
            abs(c["current_intake"] - c["target_intake"]) / c["target_intake"] * 100
        )
    if e.get("volume_score") is not None:
        m["volume_score"] = e["volume_score"]
    return m


_TREND_TEXT = {
    "weight_kg": ("Weight", "{:+.1f} kg"),
    "bodyfat_pct": ("Body fat", "{:+.1f} pts"),
    "intake_gap_pct": ("Distance from calorie target", "{:+.0f}%"),
    "volume_score": ("Training volume", "{:+.0%}"),
}


def trends(run, previous, goal):
    """Compare this run with the previous logged week, judged by this run's goal."""
    if not previous:
        return []
    now, before = _metrics(run), _metrics(previous)
    band = (run.get("exercise_result_json") or {}).get("label")
    out = []
    for key, (label, fmt) in _TREND_TEXT.items():
        if key in now and key in before:
            delta = now[key] - before[key]
            outcome = rules.trend_outcome(key, delta, goal, {"band": band})
            out.append(
                {
                    "key": key,
                    "label": label,
                    "delta": delta,
                    "text": fmt.format(delta),
                    "outcome": outcome,
                    "before": before[key],
                    "now": now[key],
                }
            )
    return out


# ---------------------------------------------------------------------------
# COACHING NOTES
# ---------------------------------------------------------------------------
def generate_insights(user, run_like, goal):
    goal = rules.norm_goal(goal)
    gender = user.get("gender", "male")
    ex, bmi_r, bf_r, cal_r, fused = (
        run_like.get(k)
        for k in (
            "exercise_result_json",
            "bmi_result_json",
            "bodyfat_result_json",
            "calorie_result_json",
            "fused_result_json",
        )
    )
    out = []

    def add(kind, title, text):
        out.append({"type": kind, "title": title, "text": text})

    if ex:
        label, gs = ex.get("label", ""), ex.get("group_scores", {})
        kind = rules.badge_type(rules.exercise_outcome(label, goal))
        missed = [g for g in config.EXERCISE_GROUPS if gs.get(g, 0) == 0]
        low = [g for g in config.EXERCISE_GROUPS if 0 < gs.get(g, 0) < 0.5]
        high = [g for g in config.EXERCISE_GROUPS if gs.get(g, 0) > 1.5]
        if missed:
            add(
                "warning",
                "Untrained this week",
                f"{', '.join(missed)} got no sets. {_LAG_TIPS[missed[0]]}",
            )
        if high:
            add(
                "warning",
                f"High volume: {high[0]}",
                f"{high[0]} is at {gs[high[0]]:.0%} of its weekly baseline. {_HIGH_TIPS[high[0]]}",
            )
        if low:
            add(
                "info",
                f"Low volume: {low[0]}",
                f"{low[0]} is at {gs[low[0]]:.0%} of its weekly baseline. {_LAG_TIPS[low[0]]}",
            )
        if label == "Under-training":
            text = {
                "gain_muscle": "To build muscle, aim for 10-20 hard sets per muscle per week. "
                "Add one working set per exercise each week.",
                "improve_endurance": "Endurance grows with steady, progressive volume. "
                "Add about 10% more cardio per week.",
            }.get(
                goal,
                "This week was too light to drive change. Aim for 2-3 sets per muscle group, twice a week.",
            )
            add(kind, "More training needed for your goal", text)
        elif label == "Over-training":
            add(
                kind,
                "Plan a deload",
                "Too much volume slows recovery. Every 4-6 weeks, train one week at half volume.",
            )
        elif label == "Balanced" and not missed and not high:
            trained = sum(gs.get(g, 0) > 0 for g in config.EXERCISE_GROUPS)
            add(
                kind,
                "Well-rounded week",
                f"You trained {trained} of {len(config.EXERCISE_GROUPS)} groups at a "
                "good volume for your goal. Repeat it.",
            )

    if bmi_r and bmi_r.get("bmi_value"):
        label, v = bmi_r["label"], round(bmi_r["bmi_value"], 1)
        kind = rules.badge_type(rules.bmi_outcome(label, goal))
        text = {
            "Obese": "Above 30, health risks rise. Losing 5-10% of body weight cuts them substantially: "
            "combine walking or cardio with a ~500 kcal daily deficit.",
            "Overweight": {
                "lose_fat": "A 500 kcal/day deficit is about 0.5 kg a week. Keep lifting so the loss is fat.",
                "gain_muscle": "BMI can't tell muscle from fat. Track body fat as well and keep the surplus small.",
            }.get(
                goal,
                "Slightly above the healthy range. Even 5% weight loss improves blood sugar control.",
            ),
            "Underweight": {
                "gain_muscle": "A good starting point for a lean bulk: 200-300 kcal surplus and "
                "1.6-2.2 g protein per kg.",
                "improve_endurance": "Common in endurance athletes. Watch energy levels and iron.",
            }.get(goal, "Below 18.5 can mean too little food or muscle. Eat more and lift."),
        }.get(label)
        if label == "Normal" and bmi_r.get("healthy_weight"):
            lo, hi = bmi_r["healthy_weight"]
            text = f"For {bmi_r.get('height_cm')} cm the healthy weight range is {lo}-{hi} kg, and you're in it."
        if text:
            add(kind, f"BMI {v}: {label}", text)

    if bf_r and bf_r.get("bodyfat_value") is not None:
        label, v = bf_r["label"], round(bf_r["bodyfat_value"], 1)
        kind = rules.badge_type(rules.bodyfat_outcome(label, goal))
        lo, hi = rules.bodyfat_cutoffs(gender)[1], rules.bodyfat_cutoffs(gender)[3]
        if label in ("Average", "Obese"):
            add(
                kind,
                f"Body fat {v}%: {label}",
                f"A fit range for you is about {lo}-{hi}%. Strength training "
                "plus a mild deficit lowers fat while keeping muscle.",
            )
        elif label in ("Essential", "Athletic"):
            add(
                kind,
                f"Body fat {v}%: very lean",
                "Very low body fat can affect hormones and recovery. "
                "Keep dietary fat above 20% of calories and watch your energy.",
            )
        else:
            add(
                kind,
                f"Body fat {v}%: fitness range",
                "You're in great shape. Keep protein at 1.6-2.2 g/kg "
                "and re-measure every 4-6 weeks.",
            )

    if cal_r and cal_r.get("current_intake"):
        label, cur, tgt = cal_r["label"], int(cal_r["current_intake"]), int(cal_r["target_intake"])
        kind = rules.badge_type(rules.calorie_outcome(label, goal))
        diff = cur - tgt
        plan = {
            "lose_fat": "a 20% deficit",
            "gain_muscle": "a 10% surplus",
            "maintain": "maintenance",
            "improve_endurance": "maintenance plus 5% for training",
        }[goal]
        if label == "On-target":
            add(
                kind,
                "Calories on plan",
                f"{cur} kcal matches your {tgt} kcal target ({plan}). "
                "Adjust if your weight trend disagrees after two weeks.",
            )
        elif label == "Over-eating":
            add(
                kind,
                f"{diff:+d} kcal over your target",
                f"Your target is {tgt} kcal ({plan}). "
                + (
                    "A bit over is fine while building, but more than ~0.5 kg gain a week is mostly fat."
                    if goal in ("gain_muscle", "improve_endurance")
                    else f"At this level you'd gain about {diff * 7 / 7700:.2f} kg a week."
                ),
            )
        else:
            add(
                kind,
                f"{-diff} kcal under your target",
                f"Your target is {tgt} kcal ({plan}). "
                + {
                    "gain_muscle": "You can't build muscle well in a deficit. Eat at least up to target.",
                    "improve_endurance": "Under-fuelling hurts training quality. Add carbs around sessions.",
                    "lose_fat": "That's a steeper cut than planned. Faster isn't better: it costs muscle and energy.",
                }.get(goal, "A mild deficit is fine short-term, but your goal is to hold steady."),
            )

    if user.get("age", 30) >= 40 and (ex or bmi_r):
        add(
            "tip",
            "Recovery matters more after 40",
            "Sleep 7-9 hours, keep protein around 2 g/kg, and consider creatine (3-5 g/day).",
        )

    if fused:
        arch = fused.get("archetype", "")
        if arch in _ARCHETYPE_TIPS:
            add(
                rules.badge_type(rules.archetype_outcome(arch, goal)),
                f"Behaviour profile: {arch}",
                _ARCHETYPE_TIPS[arch],
            )

    if not out:
        add("info", "Keep tracking", "Every week you log makes the trends and streaks more useful.")
    return out[:8]
