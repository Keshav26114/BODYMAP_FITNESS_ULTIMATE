"""
bodymap/ml/evaluate.py: test-set report for all 5 models.

    python -m bodymap.ml.evaluate

Per branch: accuracy and macro-F1 on held-out USERS. Fusion: archetype and
goal-alignment accuracy with exactly 1, 2, 3 and 4 tests present (averaged
over every combination), which shows how gracefully it handles missing tests.
Results are written to artifacts/checkpoints/metrics.json and shown on the
web app's "How it works" page.
"""

import itertools
import json

import torch

from bodymap import config, features


def macro_f1(y_true, y_pred, n):
    f1s = []
    for c in range(n):
        tp = sum(t == c and p == c for t, p in zip(y_true, y_pred))
        fp = sum(t != c and p == c for t, p in zip(y_true, y_pred))
        fn = sum(t == c and p != c for t, p in zip(y_true, y_pred))
        if tp + fp + fn == 0:
            continue  # class absent from this split
        f1s.append(2 * tp / (2 * tp + fp + fn))
    return sum(f1s) / len(f1s) if f1s else 0.0


def _acc(y, p):
    return sum(a == b for a, b in zip(y, p)) / max(len(y), 1)


def load_models():
    from bodymap.ml.models import BodyMapNet, make_branch

    encoders = {}
    for b in config.BRANCHES:
        m = make_branch(b)
        m.load_state_dict(torch.load(config.CHECKPOINTS[b], map_location="cpu")["state_dict"])
        encoders[b] = m.eval()
    fusion = BodyMapNet()
    fusion.load_state_dict(
        torch.load(config.CHECKPOINTS["fusion"], map_location="cpu")["state_dict"]
    )
    return encoders, fusion.eval()


def evaluate_all(test_rows, stats):
    from bodymap.ml import dataset as ds
    from bodymap.ml.models import NUM_CLASSES

    encoders, fusion = load_models()
    report = {"test_rows": len(test_rows), "branches": {}, "fusion": {}}
    print("Branch test metrics (held-out users):")
    with torch.no_grad():
        for b in config.BRANCHES:
            x, y = ds.branch_tensors(test_rows, b, stats)
            pred = encoders[b](x)[0].argmax(1).tolist()
            acc, f1 = _acc(y.tolist(), pred), macro_f1(y.tolist(), pred, NUM_CLASSES[b])
            report["branches"][b] = {
                "accuracy": round(acc, 4),
                "macro_f1": round(f1, 4),
                "rows": len(y),
            }
            print(f"  {b:9s} acc {acc:.3f}  macro-F1 {f1:.3f}  ({len(y)} rows)")

        xs, _, goal, y_arch, y_align = ds.fusion_tensors(test_rows, stats)
        emb = torch.stack([encoders[b](xs[b])[1] for b in config.BRANCHES], dim=1)
        print("Fusion by number of tests present (archetype / goal alignment accuracy):")
        for k in range(1, 5):
            accs_a, accs_l = [], []
            for combo in itertools.combinations(range(4), k):
                mask = torch.zeros(len(y_arch), 4, dtype=torch.bool)
                mask[:, list(combo)] = True
                arch, align, _ = fusion(emb, mask, goal)
                accs_a.append(_acc(y_arch.tolist(), arch.argmax(1).tolist()))
                accs_l.append(_acc(y_align.tolist(), align.argmax(1).tolist()))
            a, al = sum(accs_a) / len(accs_a), sum(accs_l) / len(accs_l)
            report["fusion"][str(k)] = {
                "archetype_accuracy": round(a, 4),
                "alignment_accuracy": round(al, 4),
            }
            print(f"  {k} present: archetype {a:.3f}  alignment {al:.3f}")
    with open(config.METRICS_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"Saved -> {config.METRICS_PATH}")
    return report


if __name__ == "__main__":
    from bodymap.ml import dataset as ds

    evaluate_all(ds.split_by_user(ds.read_rows())["test"], features.load_impute_stats())
