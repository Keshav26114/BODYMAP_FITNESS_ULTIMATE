"""
scripts/super_demo.py: fill the app with demo members and several weeks of
history, run through the real models, so dashboards, streaks, trends and goal
changes have something to show.

    python scripts/super_demo.py            # 6 weeks per member
    python scripts/super_demo.py --weeks 8

Every demo member's name ends in " (demo)" and their password is Demo#2025.
Re-running deletes and recreates the demo members; other accounts are untouched.

Scenarios
  Marcus Chen    gain_muscle        heavy training, eats a surplus: good streaks
  Priya Sharma   lose_fat           steady deficit, weight falls each week
  Jamal Carter   improve_endurance  cardio-led, fuelled well
  Elena Petrova  maintain           balanced everything
  Tom Walsh      gain_muscle        never trains chest, under-eats
  Aisha Bello    lose_fat           over-trains and over-eats
  Diego Ramirez  maintain           weight creeps up into "Obese"
  Sara Kim       improve_endurance  alternates good and bad weeks: no streak
  Liam O'Brien   gain_muscle        skips a week, so the streak restarts
  Nadia Hassan   lose_fat -> gain_muscle halfway: old weeks keep the old goal
"""

import argparse
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bodymap import config  # noqa: E402
from bodymap.db import database as db  # noqa: E402
from bodymap.web.services import weeks as week_store  # noqa: E402

PASSWORD = "Demo#2025"
SUFFIX = " (demo)"


def exercise(scale=1.0, zero=(), cardio=1.0, rng=random):
    """Sets per exercise around each one's typical weekly baseline."""
    out = {}
    for e in config.EXERCISES:
        s = cardio if e["group"] == "Cardio" else scale
        v = (
            0
            if e["group"] in zero
            else max(0, round(e["baseline"] / 1.6 * s * rng.uniform(0.8, 1.2)))
        )
        out[f"{e['id']}_sets"] = float(v)
    return out


def inputs(height, weight, neck, waist, hip, intake, activity=2, **ex):
    return {
        "exercise": exercise(**ex),
        "height_cm": height,
        "weight_kg": weight,
        "neck_cm": neck,
        "waist_cm": waist,
        "hip_cm": hip,
        "activity_level": activity,
        "current_intake": intake,
        "known_height_cm": height,
        "known_weight_kg": weight,
    }


# name, age, gender, goal, builder(week_index, rng) -> inputs or None (= skipped week)
SCENARIOS = [
    (
        "Marcus Chen",
        27,
        "male",
        "gain_muscle",
        lambda i, r: inputs(180, 84 + 0.3 * i, 41, 82, None, 3300, 3, scale=1.4, rng=r),
    ),
    (
        "Priya Sharma",
        31,
        "female",
        "lose_fat",
        lambda i, r: inputs(
            163, 74 - 0.6 * i, 33, 86 - 0.8 * i, 104 - 0.5 * i, 1650, 2, scale=1.0, rng=r
        ),
    ),
    (
        "Jamal Carter",
        35,
        "male",
        "improve_endurance",
        lambda i, r: inputs(178, 70, 37, 78, None, 2950, 3, scale=0.6, cardio=2.0, rng=r),
    ),
    (
        "Elena Petrova",
        42,
        "female",
        "maintain",
        lambda i, r: inputs(168, 62, 32, 72, 97, 2050, 2, scale=1.0, rng=r),
    ),
    (
        "Tom Walsh",
        22,
        "male",
        "gain_muscle",
        lambda i, r: inputs(183, 68, 36, 76, None, 2200, 3, scale=1.0, zero=("Chest",), rng=r),
    ),
    (
        "Aisha Bello",
        29,
        "female",
        "lose_fat",
        lambda i, r: inputs(165, 82, 35, 94, 110, 2900, 2, scale=3.2, rng=r),
    ),
    (
        "Diego Ramirez",
        38,
        "male",
        "maintain",
        lambda i, r: inputs(172, 86 + 1.5 * i, 42, 100 + i, None, 3100, 1, scale=0.5, rng=r),
    ),
    (
        "Sara Kim",
        26,
        "female",
        "improve_endurance",
        lambda i, r: inputs(
            160,
            55,
            31,
            68,
            93,
            2300 if i % 2 else 1300,
            3,
            scale=0.6,
            cardio=2.0 if i % 2 else 0.2,
            rng=r,
        ),
    ),
    (
        "Liam O'Brien",
        24,
        "male",
        "gain_muscle",
        lambda i, r: (
            None if i == 3 else inputs(176, 75 + 0.2 * i, 38, 80, None, 3100, 3, scale=1.3, rng=r)
        ),
    ),
    (
        "Nadia Hassan",
        33,
        "female",
        "lose_fat",
        lambda i, r: inputs(
            166,
            66 - 0.3 * i,
            33,
            74,
            97,
            1700 if i < 3 else 2400,
            2,
            scale=1.0 if i < 3 else 1.4,
            rng=r,
        ),
    ),
]
GOAL_SWITCH = {"Nadia Hassan": (3, "gain_muscle")}  # week index -> new goal


def wipe():
    for u in db.list_users():
        if u["name"].endswith(SUFFIX):
            db.delete_user(u["unique_id"])


def _backdate(table, column, key, uid, day):
    """Demo only: give the newest row the simulated date instead of today's."""
    with db.db() as conn:
        conn.execute(
            f"UPDATE {table} SET {column} = ? WHERE {key} = "
            f"(SELECT MAX({key}) FROM {table} WHERE unique_id = ?)",
            (f"{day.isoformat()}T12:00:00+00:00", uid),
        )


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--weeks", type=int, default=6)
    p.add_argument("--seed", type=int, default=7)
    args = p.parse_args()
    rng = random.Random(args.seed)
    wipe()
    this_monday = date.today() - timedelta(days=date.today().weekday())
    print(f"{'Member':<24} {'ID':<10} {'Goal now':<18} Weeks")
    for name, age, gender, goal, build in SCENARIOS:
        uid = db.create_user(name + SUFFIX, age, gender, goal, PASSWORD)
        first_week = this_monday - timedelta(weeks=args.weeks - 1)
        _backdate("goal_history", "changed_at", "id", uid, first_week - timedelta(days=1))
        logged = 0
        for i in range(args.weeks):
            switch = GOAL_SWITCH.get(name)
            week = this_monday - timedelta(weeks=args.weeks - 1 - i)
            if switch and i == switch[0]:
                db.update_profile(uid, body_goal=switch[1])
                _backdate("goal_history", "changed_at", "id", uid, week - timedelta(days=1))
            data = build(i, rng)
            if data is None:
                continue
            tests = ["exercise", "bmi", "bodyfat", "calories"]
            logged_on = min(week + timedelta(days=rng.randint(0, 6)), date.today())
            week_store.save_week(db.get_user(uid), tests, data, True, week, logged_on)
            _backdate("test_runs", "run_at", "run_id", uid, logged_on)
            logged += 1
        print(f"{name + SUFFIX:<24} {uid:<10} {db.get_user(uid)['body_goal']:<18} {logged}")
    print(f"\nPassword for every demo member: {PASSWORD}")


if __name__ == "__main__":
    main()
