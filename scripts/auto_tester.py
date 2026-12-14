"""
scripts/auto_tester.py: poke the trained models from the command line, no web app needed.

    python scripts/auto_tester.py --random 10                  # 10 random people, all tests + fusion
    python scripts/auto_tester.py --random 5 --present bmi,calories --goal gain_muscle
    python scripts/auto_tester.py --scenario buff              # one named preset
    python scripts/auto_tester.py --manual                     # type the values yourself

Presets: obese, buff, skinny, average, endurance.
"""

import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bodymap import config  # noqa: E402
from bodymap.web.services import inference  # noqa: E402

# (gender, age, height, weight, neck, waist, hip, intake, activity, resistance scale, cardio scale)
SCENARIOS = {
    "obese": ("male", 45, 175, 118, 44, 122, None, 3400, 0, 0.2, 0.1),
    "buff": ("male", 28, 182, 90, 42, 84, None, 3300, 3, 1.8, 0.6),
    "skinny": ("female", 22, 168, 50, 29, 64, 86, 1700, 2, 0.3, 1.0),
    "average": ("female", 35, 165, 64, 32, 76, 99, 2000, 2, 1.0, 1.0),
    "endurance": ("male", 31, 178, 68, 36, 76, None, 3000, 4, 0.4, 2.4),
}


def build(gender, age, h, w, neck, waist, hip, intake, act, res, cardio, rng):
    ex = {
        f"{e['id']}_sets": round(
            e["baseline"]
            / 1.6
            * (cardio if e["group"] == "Cardio" else res)
            * rng.uniform(0.7, 1.3)
        )
        for e in config.EXERCISES
    }
    user = {"gender": gender, "age": age}
    inputs = {
        "exercise": {k: float(v) for k, v in ex.items()},
        "height_cm": h,
        "weight_kg": w,
        "neck_cm": neck,
        "waist_cm": waist,
        "hip_cm": hip if gender == "female" else None,
        "activity_level": act,
        "current_intake": intake,
        "known_height_cm": h,
        "known_weight_kg": w,
    }
    return user, inputs


def random_person(rng):
    g = rng.choice(["male", "female"])
    h = rng.gauss(175.3, 7.4) if g == "male" else rng.gauss(161.5, 6.8)  # CDC NHANES means
    bmi = rng.uniform(17, 38)
    w = bmi * (h / 100) ** 2
    neck = (34 if g == "female" else 38) + (bmi - 24) * 0.4
    waist = h * (0.42 + (bmi - 18) * 0.012)
    hip = waist + rng.uniform(15, 28)
    return build(
        g,
        rng.randint(18, 70),
        round(h, 1),
        round(w, 1),
        round(neck, 1),
        round(waist, 1),
        round(hip, 1),
        rng.randrange(1300, 3800, 50),
        rng.randint(0, 4),
        rng.uniform(0, 2.2),
        rng.uniform(0, 2.4),
        rng,
    )


def ask(label, cast=float):
    v = input(f"{label}: ").strip()
    return cast(v) if v else None


def manual(rng):
    g = input("gender (male/female): ").strip() or "male"
    return build(
        g,
        ask("age", int) or 30,
        ask("height cm"),
        ask("weight kg"),
        ask("neck cm"),
        ask("waist cm"),
        ask("hip cm") if g == "female" else None,
        ask("daily kcal"),
        ask("activity 0-4", int) or 2,
        ask("resistance volume x typical (e.g. 1.0)") or 1.0,
        ask("cardio volume x typical") or 1.0,
        rng,
    )


def show(i, user, inputs, res):
    e, b, f, c, p = (
        res.get(k)
        for k in (
            "exercise_result",
            "bmi_result",
            "bodyfat_result",
            "calorie_result",
            "fused_result",
        )
    )
    cols = [
        f"{i:>3}",
        f"{user['gender'][0]}{user['age']}",
        f"{b['bmi_value']:.1f} {b['label']}" if b and b.get("bmi_value") else "-",
        f"{f['bodyfat_value']:.1f}% {f['label']}"
        if f and f.get("bodyfat_value") is not None
        else "-",
        e["label"] if e else "-",
        c["label"] if c else "-",
        f"{p['archetype']} ({p['confidence']:.0%}) / {p['alignment']}" if p else "-",
    ]
    print(" | ".join(cols))


def main():
    p = argparse.ArgumentParser(description="Bodymap Fitness Ultimate: model sanity checker.")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--random", type=int, metavar="N")
    mode.add_argument("--scenario", choices=SCENARIOS)
    mode.add_argument("--manual", action="store_true")
    p.add_argument(
        "--present", default=",".join(config.BRANCHES), help="tests to run, e.g. bmi,calories"
    )
    p.add_argument("--goal", default="maintain", choices=config.GOAL_LABELS)
    p.add_argument("--no-fusion", action="store_true")
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    tests = [t for t in a.present.split(",") if t in config.BRANCHES]
    rng = random.Random(a.seed)
    if not inference.models_ready():
        sys.exit("Models are not trained yet. Run: python -m bodymap.ml.train")
    people = (
        [random_person(rng) for _ in range(a.random)]
        if a.random
        else [build(*SCENARIOS[a.scenario], rng)]
        if a.scenario
        else [manual(rng)]
    )
    print(
        f"goal={a.goal} tests={','.join(tests)}\n  # | who | BMI | body fat | training | calories | profile"
    )
    for i, (user, inputs) in enumerate(people, 1):
        show(i, user, inputs, inference.analyse(user, a.goal, inputs, tests, not a.no_fusion))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("\nCancelled.") from None
