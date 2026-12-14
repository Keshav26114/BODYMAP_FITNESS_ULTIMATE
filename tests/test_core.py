import csv

import pytest

from bodymap import config, features, rules
from bodymap.data import generator


def test_formulas():
    assert rules.bmi(180, 81) == pytest.approx(25.0, abs=0.01)
    bf = rules.navy_bodyfat("male", 178, 38, 85, None)
    assert 10 < bf < 25
    assert rules.navy_bodyfat("female", 165, 33, 80, None) is None  # women need hip
    assert rules.calorie_target("male", 30, 180, 80, 2, "lose_fat") == pytest.approx(
        rules.maintenance_kcal("male", 30, 180, 80, 2) * 0.8
    )


def test_outcomes_depend_on_goal():
    assert rules.calorie_outcome("Over-eating", "gain_muscle") != rules.calorie_outcome(
        "Over-eating", "lose_fat"
    )
    assert rules.alignment_band(["good", "good"]) == 2
    assert rules.alignment_band(["bad", "bad"]) == 0
    assert rules.alignment_band([]) is None


def test_parse_number_bounds():
    assert config.parse_number("180", "height_cm") == 180
    for bad in ("", "abc", "nan", "inf", "9999"):
        assert config.parse_number(bad, "height_cm") is None


def test_password_policy_and_generator():
    assert not config.validate_password_policy("short")[0]
    for _ in range(20):
        assert config.validate_password_policy(config.generate_password())[0]


def test_feature_sizes_match_models():
    stats = {"numeric": {f: {"mean": 0.0, "std": 1.0} for f in features.STATS_FIELDS}}
    raw = {
        "height_cm": 170,
        "weight_kg": 70,
        "age": 30,
        "gender": "male",
        "neck_cm": 36,
        "waist_cm": 82,
        "hip_cm": None,
        "activity_level": 2,
        "current_intake": 2200,
    }
    for branch in config.BRANCHES:
        assert len(features.BUILDERS[branch](raw, stats, "maintain")) == features.input_dim(branch)


def test_generator_small_run(tmp_path):
    path = tmp_path / "logs.csv"
    generator.generate(30, seed=1, path=str(path))
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    assert len(rows) >= 30 * config.WEEKS_PER_USER[0]
    heights = [float(r["height_cm"]) for r in rows if r["height_cm"]]
    assert 130 < min(heights) and max(heights) < 215
    for r in rows:
        assert r["archetype_label"] != "" and r["alignment_label"] != ""


def test_models_forward_shapes():
    torch = pytest.importorskip("torch")
    from bodymap.ml.models import BodyMapNet, make_branch

    enc = make_branch("bmi")
    logits, emb = enc(torch.zeros(3, features.input_dim("bmi")))
    assert logits.shape == (3, 4) and emb.shape == (3, config.EMBED_DIM)
    net = BodyMapNet()
    mask = torch.tensor([[True, False, True, False]] * 3)
    a, al, xy = net(torch.zeros(3, 4, config.EMBED_DIM), mask, torch.zeros(3, 4))
    assert a.shape == (3, 5) and al.shape == (3, 3) and xy.shape == (3, 2)
