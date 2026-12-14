"""
bodymap/ml/dataset.py: CSV -> user-level splits -> tensors.

The split is by USER (70/15/15), not by row. The first version split rows,
so weeks from the same person landed in both train and test and the test
score was inflated. Impute/normalisation stats come from the train split only.
"""

import csv
import random
import statistics

import torch

from bodymap import config, features, rules

_INT = {
    "user_id",
    "week",
    "age",
    "exercise_label",
    "bmi_label",
    "bodyfat_label",
    "calorie_label",
    "archetype_label",
    "alignment_label",
} | {f"has_{b}" for b in config.BRANCHES}
_TEXT = {"persona", "subtype", "gender", "goal", "activity_level"}
LABEL_COL = {
    "exercise": "exercise_label",
    "bmi": "bmi_label",
    "bodyfat": "bodyfat_label",
    "calories": "calorie_label",
}


def read_rows(path=config.RAW_LOGS_PATH):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            row = {}
            for k, v in raw.items():
                row[k] = None if v == "" else v if k in _TEXT else int(v) if k in _INT else float(v)
            rows.append(row)
    return rows


def split_by_user(rows, seed=config.RANDOM_SEED, train=0.70, val=0.15):
    users = sorted({r["user_id"] for r in rows})
    random.Random(seed).shuffle(users)
    n_tr, n_va = int(len(users) * train), int(len(users) * val)
    bucket = {u: "train" for u in users[:n_tr]}
    bucket.update({u: "val" for u in users[n_tr : n_tr + n_va]})
    out = {"train": [], "val": [], "test": []}
    for r in rows:
        out[bucket.get(r["user_id"], "test")].append(r)
    return out


def compute_stats(train_rows):
    def derived(r, f):
        if f == "bmi":
            return rules.bmi(r["height_cm"], r["weight_kg"])
        if f == "navy_bf":
            return rules.navy_bodyfat(
                r["gender"], r["height_cm"], r["neck_cm"], r["waist_cm"], r["hip_cm"]
            )
        return r.get(f)

    numeric = {}
    for f in features.STATS_FIELDS:
        vals = [v for v in (derived(r, f) for r in train_rows) if v is not None]
        numeric[f] = {"mean": statistics.fmean(vals), "std": statistics.pstdev(vals) or 1.0}
    return {"numeric": numeric}


def branch_raw(row, branch):
    """The raw dict the web form would produce for this branch."""
    if branch == "exercise":
        return {
            f"group_{g.lower()}_sets": row[f"group_{g.lower()}_sets"]
            for g in config.EXERCISE_GROUPS
        }
    base = {"gender": row["gender"], "age": row["age"], "height_cm": row["height_cm"]}
    if branch == "bmi":
        return {**base, "weight_kg": row["weight_kg"]}
    if branch == "bodyfat":
        return {
            **base,
            "neck_cm": row["neck_cm"],
            "waist_cm": row["waist_cm"],
            "hip_cm": row["hip_cm"],
        }
    return {
        **base,
        "weight_kg": row["weight_kg"],
        "current_intake": row["current_intake"],
        "activity_level": config.ACTIVITY_IDS[row["activity_level"]],
    }


def branch_tensors(rows, branch, stats, only_present=True):
    if only_present:
        rows = [r for r in rows if r[f"has_{branch}"]]
    x = torch.tensor(
        [features.BUILDERS[branch](branch_raw(r, branch), stats, r["goal"]) for r in rows],
        dtype=torch.float32,
    )
    y = torch.tensor([r[LABEL_COL[branch]] for r in rows], dtype=torch.long)
    return x, y


def fusion_tensors(rows, stats):
    xs = {b: branch_tensors(rows, b, stats, only_present=False)[0] for b in config.BRANCHES}
    mask = torch.tensor([[bool(r[f"has_{b}"]) for b in config.BRANCHES] for r in rows])
    goal = torch.tensor([features.goal_onehot(r["goal"]) for r in rows], dtype=torch.float32)
    y_arch = torch.tensor([r["archetype_label"] for r in rows], dtype=torch.long)
    y_align = torch.tensor([r["alignment_label"] for r in rows], dtype=torch.long)
    return xs, mask, goal, y_arch, y_align
