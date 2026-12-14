"""
bodymap/data/generator.py: simulate a population of users week by week.

    python -m bodymap.data.generator [--users 4000] [--seed 42]

Writes artifacts/data/raw/weekly_logs.csv, one row per user-week. Compared
with the first version (600 users, independent rows, hand-picked waist sizes):

* Bodies come from published distributions. Adult height by sex follows CDC
  NHANES (men ~175 cm, women ~161 cm); BMI and body-fat ranges follow WHO and
  ACE bands. See docs/REFERENCES.md.
* Measurements are internally consistent. Waist is solved from the U.S. Navy
  equation for the person's true body fat, then tape noise (+-1 cm) is added,
  so the inputs actually carry the information the labels are based on.
* Users are longitudinal. Weight moves with energy balance (7,700 kcal per kg,
  partly offset by adaptation), body fat moves with how that weight is
  partitioned (more lean mass kept when lifting), training follows seasons,
  progression, deload and holiday weeks, and ~15% of users switch goals.
* Self-reported intake is biased low (under-reporting is common in diet
  surveys), adherence varies per user, and each user has their own habit of
  which tests they bother to log, so missing data looks like real usage.
* Labels come from bodymap/rules.py, the same rulebook the web app uses.
"""

import argparse
import csv
import math
import os
import random

from bodymap import config, rules

PERSONAS = {  # weight, BMI range, body-fat range (male; female adds 7-9), activity choices
    "obese_sedentary": (0.24, (30, 40), (26, 36), ["sedentary", "light"]),
    "buff_muscular": (0.15, (25, 30), (10, 17), ["moderate", "active"]),
    "skinny_athlete": (0.12, (18, 22), (7, 13), ["active", "very_active"]),
    "average_balanced": (0.34, (21, 27.5), (15, 24), ["light", "moderate"]),
    "endurance_focused": (0.15, (19, 23.5), (8, 15), ["active", "very_active"]),
}
# (resistance multiplier range, cardio multiplier range) on the group baselines
VOLUME = {
    "obese_sedentary": ((0.05, 0.45), (0.2, 1.0)),
    "buff_muscular": ((1.05, 1.95), (0.3, 0.8)),
    "skinny_athlete": ((0.35, 0.75), (0.9, 1.5)),
    "average_balanced": ((0.55, 1.15), (0.4, 1.0)),
    "endurance_focused": ((0.25, 0.65), (1.2, 2.4)),
}
HABIT_INTAKE = {
    "obese_sedentary": 1.22,
    "buff_muscular": 1.08,
    "skinny_athlete": 0.94,
    "average_balanced": 1.02,
    "endurance_focused": 0.98,
}
GOAL_AFFINITY = {
    "obese_sedentary": {
        "lose_fat": 0.60,
        "maintain": 0.15,
        "improve_endurance": 0.15,
        "gain_muscle": 0.10,
    },
    "buff_muscular": {
        "gain_muscle": 0.45,
        "maintain": 0.30,
        "improve_endurance": 0.10,
        "lose_fat": 0.15,
    },
    "skinny_athlete": {
        "gain_muscle": 0.40,
        "improve_endurance": 0.25,
        "maintain": 0.20,
        "lose_fat": 0.15,
    },
    "average_balanced": {
        "maintain": 0.30,
        "lose_fat": 0.30,
        "gain_muscle": 0.25,
        "improve_endurance": 0.15,
    },
    "endurance_focused": {
        "improve_endurance": 0.50,
        "maintain": 0.25,
        "lose_fat": 0.15,
        "gain_muscle": 0.10,
    },
}
SUBTYPE_BIAS = {
    "balanced": {},
    "push_focused": {"Chest": 1.4, "Shoulder": 1.3, "Triceps": 1.3, "Biceps": 0.6},
    "pull_focused": {"Biceps": 1.4, "Shoulder": 1.2, "Chest": 0.7, "Triceps": 0.7},
    "legs_focused": {"Quads": 1.5, "Hamstrings": 1.4, "Calves": 1.4, "Chest": 0.7},
    "upper_only": {"Quads": 0.2, "Hamstrings": 0.2, "Calves": 0.2, "Chest": 1.3, "Biceps": 1.3},
    "calisthenics": {"Abs": 1.5, "Chest": 1.2, "Quads": 0.8},
}
HEIGHT = {"male": (175.3, 7.4), "female": (161.5, 6.8)}  # CDC NHANES adult means / SD


def _navy_girths(sex, bf, height, neck, whr):
    """Invert the Navy equation: (waist, hip) that give body-fat `bf`.
    Women's equation fixes waist + hip, split using the user's waist-to-hip ratio."""
    density = 495.0 / (bf + 450.0)
    if sex == "female":
        total = 10 ** ((1.29579 + 0.22100 * math.log10(height) - density) / 0.35004) + neck
        hip = total / (1 + whr)
        return total - hip, hip
    return neck + 10 ** ((1.0324 + 0.15456 * math.log10(height) - density) / 0.19077), None


class SimUser:
    def __init__(self, uid, rng):
        self.uid, self.rng = uid, rng
        self.gender = rng.choices(["male", "female", "other"], [0.48, 0.48, 0.04])[0]
        self.sex = self.gender if self.gender != "other" else rng.choice(["male", "female"])
        self.age = int(min(75, max(18, rng.gauss(37, 12))))
        names, weights = zip(*((p, v[0]) for p, v in PERSONAS.items()))
        self.persona = rng.choices(names, weights)[0]
        _, bmi_rng, bf_rng, acts = PERSONAS[self.persona]
        self.subtype = rng.choice(list(SUBTYPE_BIAS))
        self.height = min(205, max(145, rng.gauss(*HEIGHT[self.sex])))
        self.weight = rng.uniform(*bmi_rng) * (self.height / 100) ** 2
        self.bf = rng.uniform(*bf_rng) + (rng.uniform(7, 9) if self.sex == "female" else 0)
        self.bf += max(0, self.age - 40) * 0.08  # fat creeps up with age
        self.activity = config.ACTIVITY_IDS[rng.choice(acts)]
        goals, gw = zip(*GOAL_AFFINITY[self.persona].items())
        self.goal = rng.choices(goals, gw)[0]
        self.switch_week = rng.randint(3, 12) if rng.random() < 0.15 else None
        self.adherence = rng.uniform(0.3, 1.0)
        self.underreport = rng.uniform(0.80, 1.02)
        self.res_mult = rng.uniform(*VOLUME[self.persona][0])
        self.card_mult = rng.uniform(*VOLUME[self.persona][1])
        self.neck_base = rng.gauss(38.5 if self.sex == "male" else 33.0, 1.6)
        self.whr = rng.gauss(0.78, 0.05)  # waist-to-hip ratio (women)
        self.p_test = {
            "exercise": rng.uniform(0.5, 0.97),
            "bmi": rng.uniform(0.4, 0.95),
            "bodyfat": rng.uniform(0.2, 0.85),
            "calories": rng.uniform(0.3, 0.9),
        }
        self.start_week = rng.randint(1, 52)

    def week_volume(self, week_idx):
        rng = self.rng
        woy = (self.start_week + week_idx - 1) % 52 + 1
        season = 1.12 if woy <= 6 else 0.85 if 27 <= woy <= 35 else 0.75 if woy >= 50 else 1.0
        if rng.random() < 0.05:
            season *= 0.15  # holiday / sick week
        elif week_idx % 6 == 5 and self.res_mult > 1.0 and rng.random() < 0.5:
            season *= 0.5  # deload
        progression = 1 + 0.01 * week_idx * self.adherence
        goal_res = {
            "gain_muscle": 1.15,
            "lose_fat": 1.0,
            "maintain": 1.0,
            "improve_endurance": 0.9,
        }[self.goal]
        goal_card = {
            "gain_muscle": 0.85,
            "lose_fat": 1.2,
            "maintain": 1.0,
            "improve_endurance": 1.35,
        }[self.goal]
        bias = SUBTYPE_BIAS[self.subtype]
        out = {}
        for g in config.EXERCISE_GROUPS:
            if g == "Cardio":
                m = self.card_mult * goal_card
            else:
                m = self.res_mult * goal_res * progression * bias.get(g, 1.0)
            v = config.EXERCISE_GROUP_BASELINES[g] * m * season * rng.gauss(1.0, 0.12)
            out[g] = max(0.0, round(v))
        return out

    def step(self, week_idx):
        """Simulate one week and return a labelled row (before missingness)."""
        rng = self.rng
        if self.switch_week == week_idx:
            self.goal = rng.choice([g for g in rules.GOALS if g != self.goal])
        sets = self.week_volume(week_idx)
        ratios = rules.group_ratios(sets)
        res_ratio = sum(ratios[g] for g in config.RESISTANCE_GROUPS) / len(config.RESISTANCE_GROUPS)

        maintenance = rules.maintenance_kcal(
            self.sex, self.age, self.height, self.weight, self.activity
        )
        maintenance += 35 * sets["Cardio"]  # cardio burns extra
        plan = maintenance * config.GOAL_CALORIE_FACTOR[self.goal]
        habit = maintenance * HABIT_INTAKE[self.persona]
        true_intake = (self.adherence * plan + (1 - self.adherence) * habit) * rng.gauss(1.0, 0.06)

        # Measured values for this week (labels use these, so models can learn them).
        height = round(self.height + rng.gauss(0, 0.4), 1)
        weight = round(self.weight + rng.gauss(0, 0.4), 1)
        neck = round(
            self.neck_base + 0.12 * (rules.bmi(self.height, self.weight) - 25) + rng.gauss(0, 0.5),
            1,
        )
        waist, hip = _navy_girths(self.sex, self.bf, self.height, neck, self.whr)
        waist = round(waist + rng.gauss(0, 1.0), 1)
        hip = round(hip + rng.gauss(0, 1.0), 1) if hip else None
        reported = round(true_intake * self.underreport, -1)
        target = rules.calorie_target(
            self.gender, self.age, height, weight, self.activity, self.goal
        )

        bmi_val = rules.bmi(height, weight)
        labels = {
            "exercise_label": rules.exercise_band(sets, self.goal),
            "bmi_label": rules.bmi_band(bmi_val),
            "bodyfat_label": rules.bodyfat_band(self.bf, self.gender),
            "calorie_label": rules.calorie_band(reported, target),
        }
        arch = rules.archetype_for(bmi_val, labels["bodyfat_label"], res_ratio, ratios["Cardio"])
        outs = [
            rules.exercise_outcome(config.TRAINING_ADEQUACY[labels["exercise_label"]], self.goal),
            rules.bmi_outcome(config.BMI_BANDS[labels["bmi_label"]], self.goal),
            rules.bodyfat_outcome(config.BODYFAT_BANDS[labels["bodyfat_label"]], self.goal),
            rules.calorie_outcome(config.CALORIE_BANDS[labels["calorie_label"]], self.goal),
            rules.archetype_outcome(config.ARCHETYPES[arch], self.goal),
        ]
        row = {
            "user_id": self.uid,
            "week": week_idx + 1,
            "persona": self.persona,
            "subtype": self.subtype,
            "gender": self.gender,
            "age": self.age,
            "goal": self.goal,
            "activity_level": config.ACTIVITY_LEVELS[self.activity],
            "height_cm": height,
            "weight_kg": weight,
            "neck_cm": neck,
            "waist_cm": waist,
            "hip_cm": hip if self.gender == "female" else None,
            "current_intake": reported,
            "true_bodyfat": round(self.bf, 2),
            **labels,
            "archetype_label": arch,
            "alignment_label": rules.alignment_band(outs),
        }
        row.update({f"group_{g.lower()}_sets": v for g, v in sets.items()})

        # Physiology for next week: energy balance -> weight -> fat/lean split.
        delta_kg = (true_intake - maintenance) * 7 / 7700 * 0.8 + rng.gauss(0, 0.25)
        fat_share = (
            (0.75 if res_ratio < 0.6 else 0.85)
            if delta_kg < 0
            else (0.4 if res_ratio >= 0.8 else 0.7)
        )
        fat_mass = self.bf / 100 * self.weight + fat_share * delta_kg
        self.weight = max(38.0, self.weight + delta_kg)
        self.bf = min(55.0, max(4.0, 100 * fat_mass / self.weight))
        return row

    def missingness(self, row):
        rng = self.rng
        has = {b: rng.random() < p for b, p in self.p_test.items()}
        if not any(has.values()):
            has[rng.choice(config.BRANCHES)] = True
        row.update({f"has_{b}": int(v) for b, v in has.items()})
        for g in config.EXERCISE_GROUPS:  # skipped a group's fields
            if rng.random() < 0.06:
                row[f"group_{g.lower()}_sets"] = None
        for field, p in (
            ("height_cm", 0.08),
            ("weight_kg", 0.08),
            ("neck_cm", 0.08),
            ("hip_cm", 0.10),
            ("current_intake", 0.05),
        ):
            if rng.random() < p:
                row[field] = None
        return row


FIELDNAMES = (
    ["user_id", "week", "persona", "subtype", "gender", "age", "goal", "activity_level"]
    + [f"group_{g.lower()}_sets" for g in config.EXERCISE_GROUPS]
    + ["height_cm", "weight_kg", "neck_cm", "waist_cm", "hip_cm", "current_intake", "true_bodyfat"]
    + [f"has_{b}" for b in config.BRANCHES]
    + [
        "exercise_label",
        "bmi_label",
        "bodyfat_label",
        "calorie_label",
        "archetype_label",
        "alignment_label",
    ]
)


def generate(
    n_users=config.NUM_SYNTHETIC_USERS, seed=config.RANDOM_SEED, path=config.RAW_LOGS_PATH
):
    rng = random.Random(seed)
    rows = []
    for uid in range(1, n_users + 1):
        user = SimUser(uid, rng)
        for w in range(rng.randint(*config.WEEKS_PER_USER)):
            rows.append(user.missingness(user.step(w)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: ("" if r.get(k) is None else r[k]) for k in FIELDNAMES})
    return rows


def _summary(rows):
    def dist(key, vocab):
        counts = {}
        for r in rows:
            counts[vocab[r[key]]] = counts.get(vocab[r[key]], 0) + 1
        return ", ".join(f"{k} {100 * v / len(rows):.0f}%" for k, v in sorted(counts.items()))

    print(f"{len(rows)} weeks from {len({r['user_id'] for r in rows})} users")
    for key, vocab in (
        ("exercise_label", config.TRAINING_ADEQUACY),
        ("bmi_label", config.BMI_BANDS),
        ("bodyfat_label", config.BODYFAT_BANDS),
        ("calorie_label", config.CALORIE_BANDS),
        ("archetype_label", config.ARCHETYPES),
        ("alignment_label", config.ALIGNMENT_BANDS),
    ):
        print(f"  {key:16s} {dist(key, vocab)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--users", type=int, default=config.NUM_SYNTHETIC_USERS)
    ap.add_argument("--seed", type=int, default=config.RANDOM_SEED)
    args = ap.parse_args()
    _summary(generate(args.users, args.seed))
    print(f"Saved -> {config.RAW_LOGS_PATH}")
