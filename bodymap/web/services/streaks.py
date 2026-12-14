"""
bodymap/web/services/streaks.py: consecutive-WEEK streaks.

For each metric, walk the logged weeks from newest to oldest and count how
many calendar weeks in a row it stayed good (or bad) news. Each week is
judged against the goal stored on that week's run, so a goal change does not
rewrite your past. A "neutral" week ends a streak; a week where the test
wasn't run is skipped when finding the newest data but breaks the chain.
Only streaks of 2+ weeks are shown.
"""

from datetime import date

from bodymap import config
from bodymap.web.services.insights import outcomes_for

_METRICS = [
    (
        "exercise",
        "workout",
        "Consistent training",
        "Inconsistent training",
        "{n} weeks in a row of training that fits your goal.",
        "{n} weeks in a row of over- or under-training.",
    ),
    (
        "calories",
        "eating",
        "Eating on plan",
        "Eating off plan",
        "{n} weeks in a row eating in line with your goal.",
        "{n} weeks in a row eating against your goal.",
    ),
    (
        "bmi",
        "bmi",
        "Healthy BMI",
        "BMI drifting off",
        "{n} weeks in a row with a BMI that suits your goal.",
        "{n} weeks in a row with a BMI working against your goal.",
    ),
    (
        "bodyfat",
        "bodyfat",
        "Body fat on track",
        "Body fat off track",
        "{n} weeks in a row with body fat that suits your goal.",
        "{n} weeks in a row with body fat working against your goal.",
    ),
    (
        "profile",
        "goal",
        "On track for your goal",
        "Off track from your goal",
        "{n} weeks in a row your profile matched your goal.",
        "{n} weeks in a row trending away from your goal.",
    ),
]


def _consecutive(newer, older):
    try:
        return (
            date.fromisoformat(newer["week_start"]) - date.fromisoformat(older["week_start"])
        ).days == 7
    except (TypeError, ValueError):
        return False


def _walk(weeks, status):
    """(direction, count) for the streak ending at the newest week with data, or None."""
    idx = next((i for i, w in enumerate(weeks) if status(w) is not None), None)
    if idx is None or status(weeks[idx]) == "neutral":
        return None
    direction, count = status(weeks[idx]), 1
    for j in range(idx + 1, len(weeks)):
        if status(weeks[j]) != direction or not _consecutive(weeks[j - 1], weeks[j]):
            break
        count += 1
    return (direction, count) if count >= 2 else None


def compute_weekly_streaks(user, weeks):
    """`weeks`: one run per logged week, newest first (db.get_weeks_for_user)."""
    fallback = (user or {}).get("body_goal")
    out = []
    for metric, key, good, bad, good_msg, bad_msg in _METRICS:

        def status(w, m=metric):
            o = outcomes_for(w, w.get("goal") or fallback).get(m)
            return None if o is None else {"good": "positive", "bad": "negative"}.get(o, "neutral")

        hit = _walk(weeks, status)
        if hit:
            d, n = hit
            out.append(
                {
                    "key": key,
                    "direction": d,
                    "count": n,
                    "label": good if d == "positive" else bad,
                    "message": (good_msg if d == "positive" else bad_msg).format(n=n),
                }
            )
    for g in config.EXERCISE_GROUPS:  # muscle groups skipped week after week

        def missed(w, g=g):
            gs = (w.get("exercise_result_json") or {}).get("group_scores")
            return None if gs is None else ("negative" if gs.get(g, 0) == 0 else "positive")

        hit = _walk(weeks, missed)
        if hit and hit[0] == "negative":
            out.append(
                {
                    "key": f"group_{g.lower()}",
                    "direction": "negative",
                    "count": hit[1],
                    "label": f"{g} skipped",
                    "message": f"No {g.lower()} work logged for {hit[1]} weeks in a row.",
                }
            )
    out.sort(key=lambda s: (s["direction"] != "positive", -s["count"]))
    return out
