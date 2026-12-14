"""
bodymap/web/services/inference.py: load the 5 trained models once and turn
form inputs into results.

analyse() is the one entry point. The submit route stores what it returns;
the live-preview API returns it as JSON while the member is still typing.

Label policy: each branch model gives a label + confidence. Where a value can
be computed exactly from the inputs (BMI, Navy body fat, calorie ratio) the
published cutoffs decide the band and the model's opinion is kept alongside,
so the number and the label next to it can never contradict each other.
"""

import threading

from bodymap import config, features, rules

_LOCK = threading.Lock()
_STATE = {"loaded": False, "error": None}


def _load():
    if _STATE["loaded"]:
        return
    with _LOCK:
        if _STATE["loaded"]:
            return
        try:
            import torch

            from bodymap.ml.evaluate import load_models

            torch.set_num_threads(1)
            _STATE["stats"] = features.load_impute_stats()
            _STATE["encoders"], _STATE["fusion"] = load_models()
            _STATE["torch"] = torch
            _STATE["error"] = None
        except (FileNotFoundError, ImportError, RuntimeError, KeyError) as exc:
            _STATE["error"] = str(exc)
            raise RuntimeError(
                "Models are not trained yet. Run: python -m bodymap.ml.train"
            ) from exc
        _STATE["loaded"] = True


def models_ready():
    try:
        _load()
        return True
    except RuntimeError:
        return False


def _probs(logits, vocab):
    p = _STATE["torch"].softmax(logits, dim=-1).squeeze(0).tolist()
    idx = max(range(len(p)), key=p.__getitem__)
    return vocab[idx], p[idx], {vocab[i]: round(v, 4) for i, v in enumerate(p)}


def _branch(name, raw, goal, vocab):
    torch = _STATE["torch"]
    x = torch.tensor([features.BUILDERS[name](raw, _STATE["stats"], goal)], dtype=torch.float32)
    with torch.no_grad():
        logits, emb = _STATE["encoders"][name](x)
    label, conf, probs = _probs(logits, vocab)
    return {"label": label, "confidence": conf, "probs": probs, "model_label": label}, emb


def _formula_label(result, label):
    if label != result["label"]:
        result["label"] = label
        result["confidence"] = result["probs"].get(label, 0.0)
    result["label_source"] = "formula"


# ---------------------------------------------------------------------------
# Form -> clean inputs (every number bounds-checked by config.parse_number)
# ---------------------------------------------------------------------------
def parse_inputs(form, prefs=None):
    num = config.parse_number
    prefs = prefs or {}
    ex = {
        f"{e['id']}_sets": num(form.get(f"ex_{e['id']}"), "exercise_sets") for e in config.EXERCISES
    }
    activity = form.get("cal_activity_level", "moderate")
    return {
        "exercise": ex,
        "height_cm": num(form.get("bmi_height_cm"), "height_cm"),
        "weight_kg": num(form.get("bmi_weight_kg"), "weight_kg"),
        "neck_cm": num(form.get("bf_neck_cm"), "neck_cm"),
        "waist_cm": num(form.get("bf_waist_cm"), "waist_cm"),
        "hip_cm": num(form.get("bf_hip_cm"), "hip_cm"),
        "activity_level": config.ACTIVITY_IDS.get(activity, 2),
        "current_intake": num(form.get("cal_current_intake"), "current_intake"),
        # saved averages fill gaps (e.g. height for body fat when BMI wasn't run)
        "known_height_cm": num(prefs.get("avg_height_cm"), "height_cm"),
        "known_weight_kg": num(prefs.get("avg_weight_kg"), "weight_kg"),
    }


def analyse(user, goal, inputs, tests, fuse):
    """Run the selected tests (+ fusion). Returns a dict of *_result entries."""
    _load()
    goal = rules.norm_goal(goal)
    gender, age = user["gender"], user["age"]
    height = inputs["height_cm"] or inputs["known_height_cm"]
    weight = inputs["weight_kg"] or inputs["known_weight_kg"]
    out, embs = {}, {}

    if "exercise" in tests:
        raw = inputs["exercise"]
        res, embs["exercise"] = _branch("exercise", raw, goal, config.TRAINING_ADEQUACY)
        totals = features.group_totals(raw)
        res["group_totals"] = {g: v for g, v in totals.items() if v is not None}
        res["group_scores"] = {
            g: (v / config.EXERCISE_GROUP_BASELINES[g] if v is not None else 0.0)
            for g, v in totals.items()
        }
        res["volume_score"] = rules.volume_score(totals, goal)
        out["exercise_result"] = res

    if "bmi" in tests:
        raw = {
            "height_cm": inputs["height_cm"],
            "weight_kg": inputs["weight_kg"],
            "age": age,
            "gender": gender,
        }
        res, embs["bmi"] = _branch("bmi", raw, goal, config.BMI_BANDS)
        res.update(
            height_cm=inputs["height_cm"],
            weight_kg=inputs["weight_kg"],
            bmi_value=rules.bmi(inputs["height_cm"], inputs["weight_kg"]),
        )
        if res["bmi_value"]:
            _formula_label(res, config.BMI_BANDS[rules.bmi_band(res["bmi_value"])])
            res["healthy_weight"] = [
                round(18.5 * (height / 100) ** 2, 1),
                round(24.9 * (height / 100) ** 2, 1),
            ]
        out["bmi_result"] = res

    if "bodyfat" in tests:
        raw = {
            "neck_cm": inputs["neck_cm"],
            "waist_cm": inputs["waist_cm"],
            "hip_cm": inputs["hip_cm"],
            "height_cm": height,
            "age": age,
            "gender": gender,
        }
        res, embs["bodyfat"] = _branch("bodyfat", raw, goal, config.BODYFAT_BANDS)
        bf = rules.navy_bodyfat(
            gender, height, inputs["neck_cm"], inputs["waist_cm"], inputs["hip_cm"]
        )
        res.update(
            neck_cm=inputs["neck_cm"],
            waist_cm=inputs["waist_cm"],
            hip_cm=inputs["hip_cm"],
            bodyfat_value=bf,
        )
        if bf is not None:
            _formula_label(res, config.BODYFAT_BANDS[rules.bodyfat_band(bf, gender)])
        out["bodyfat_result"] = res

    if "calories" in tests:
        raw = {
            "activity_level": inputs["activity_level"],
            "current_intake": inputs["current_intake"],
            "weight_kg": weight,
            "height_cm": height,
            "age": age,
            "gender": gender,
        }
        res, embs["calories"] = _branch("calories", raw, goal, config.CALORIE_BANDS)
        w = weight or (78 if gender == "male" else 66)
        h = height or (175 if gender == "male" else 162)
        maintenance = rules.maintenance_kcal(gender, age, h, w, inputs["activity_level"])
        target = maintenance * config.GOAL_CALORIE_FACTOR[goal]
        res.update(
            current_intake=inputs["current_intake"],
            maintenance_intake=round(maintenance),
            target_intake=round(target),
            activity_level=config.ACTIVITY_LEVELS[inputs["activity_level"]],
            goal_factor=config.GOAL_CALORIE_FACTOR[goal],
            estimated_body=not (weight and height),
        )
        if inputs["current_intake"]:
            res["intake_ratio"] = inputs["current_intake"] / target
            _formula_label(
                res, config.CALORIE_BANDS[rules.calorie_band(inputs["current_intake"], target)]
            )
        out["calorie_result"] = res

    if fuse and embs:
        out["fused_result"] = _fuse(embs, goal)
    return out


def _fuse(embs, goal):
    torch = _STATE["torch"]
    dim = config.EMBED_DIM
    stacked = torch.stack(
        [embs.get(b, torch.zeros(1, dim)).squeeze(0) for b in config.BRANCHES]
    ).unsqueeze(0)
    mask = torch.tensor([[b in embs for b in config.BRANCHES]])
    goal_vec = torch.tensor([features.goal_onehot(goal)], dtype=torch.float32)
    with torch.no_grad():
        arch_logits, align_logits, xy = _STATE["fusion"](stacked, mask, goal_vec)
    archetype, conf, probs = _probs(arch_logits, config.ARCHETYPES)
    alignment, a_conf, a_probs = _probs(align_logits, config.ALIGNMENT_BANDS)
    return {
        "archetype": archetype,
        "confidence": conf,
        "probs": probs,
        "archetype_label": {v: k for k, v in config.ARCHETYPES.items()}[archetype],
        "alignment": alignment,
        "alignment_confidence": a_conf,
        "alignment_probs": a_probs,
        "embedding_2d": [round(float(v), 4) for v in xy.squeeze(0).tolist()],
        "branches_used": [b for b in config.BRANCHES if b in embs],
    }
