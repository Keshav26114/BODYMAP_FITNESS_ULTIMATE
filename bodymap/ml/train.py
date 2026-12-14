"""
bodymap/ml/train.py: train the 4 branch encoders, then the fusion model.

    python -m bodymap.ml.train            # everything (~1-2 min on a laptop CPU)
    python -m bodymap.ml.train --only bmi # one branch

What changed versus the first version:
* user-level split (no leakage), stats from train only
* residual LayerNorm/GELU encoders, 32-d embeddings
* AdamW + one-cycle LR schedule, label smoothing, class-balanced loss
* early stopping on validation macro-F1 (not loss), best weights restored
* fusion: per-SAMPLE modality dropout (was one mask per batch), Transformer
  over branch + goal tokens, and a second head that predicts goal alignment
"""

import argparse
import copy
import math
import os
import time

import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

from bodymap import config, features
from bodymap.ml import dataset as ds
from bodymap.ml.evaluate import evaluate_all, macro_f1
from bodymap.ml.models import BodyMapNet, make_branch


def class_weights(y, n):
    counts = torch.bincount(y, minlength=n).float().clamp(min=1)
    w = (counts.sum() / counts).sqrt()
    return w / w.mean()


def _fit(model, train_step, val_score, n_train, label, epochs=config.MAX_EPOCHS):
    """Generic loop: AdamW + OneCycle, early stopping on a validation score."""
    opt = torch.optim.AdamW(
        model.parameters(), lr=config.LEARNING_RATE, weight_decay=config.WEIGHT_DECAY
    )
    steps = math.ceil(n_train / config.BATCH_SIZE)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=config.LEARNING_RATE, total_steps=epochs * steps, pct_start=0.15
    )
    best, best_state, patience = -1.0, None, 0
    for epoch in range(epochs):
        model.train()
        loss = train_step(opt, sched)
        model.eval()
        with torch.no_grad():
            score = val_score()
        if score > best + 1e-4:
            best, best_state, patience = score, copy.deepcopy(model.state_dict()), 0
        else:
            patience += 1
        if epoch % 5 == 0 or patience == 0:
            print(
                f"  [{label}] epoch {epoch:02d} loss {loss:.4f} val {score:.4f}{' *' if patience == 0 else ''}"
            )
        if patience >= config.EARLY_STOPPING_PATIENCE:
            break
    model.load_state_dict(best_state)
    return best


def train_branch(name, splits, stats):
    torch.manual_seed(config.RANDOM_SEED)
    xtr, ytr = ds.branch_tensors(splits["train"], name, stats)
    xva, yva = ds.branch_tensors(splits["val"], name, stats)
    model = make_branch(name)
    n_cls = model.head[-1].out_features
    loss_fn = nn.CrossEntropyLoss(
        weight=class_weights(ytr, n_cls), label_smoothing=config.LABEL_SMOOTHING
    )
    loader = DataLoader(TensorDataset(xtr, ytr), batch_size=config.BATCH_SIZE, shuffle=True)

    def step(opt, sched):
        total = 0.0
        for x, y in loader:
            logits, _ = model(x)
            loss = loss_fn(logits, y)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            total += loss.item() * len(y)
        return total / len(ytr)

    def score():
        return macro_f1(yva.tolist(), model(xva)[0].argmax(1).tolist(), n_cls)

    print(f"\n=== {name}: {len(ytr)} train / {len(yva)} val rows ===")
    best = _fit(model, step, score, len(ytr), name)
    torch.save(
        {
            "state_dict": model.state_dict(),
            "input_dim": features.input_dim(name),
            "val_macro_f1": best,
        },
        config.CHECKPOINTS[name],
    )
    return model


def embed_all(encoders, xs):
    with torch.no_grad():
        return torch.stack([encoders[b](xs[b])[1] for b in config.BRANCHES], dim=1)


def map_targets(labels, radius=3.0):
    angles = labels.float() * (2 * math.pi / len(config.ARCHETYPES))
    return torch.stack([radius * torch.cos(angles), radius * torch.sin(angles)], dim=1)


def sample_mask(real, keep=config.MODALITY_KEEP_PROB, gen=None):
    """Per-sample modality dropout that never drops every measured branch."""
    drop = torch.rand(real.shape, generator=gen) < keep
    mask = real & drop
    empty = ~mask.any(1)
    if empty.any():
        pick = torch.multinomial(real[empty].float(), 1, generator=gen).squeeze(1)
        mask[empty.nonzero().squeeze(1), pick] = True
    return mask


def train_fusion(encoders, splits, stats):
    torch.manual_seed(config.RANDOM_SEED)
    for e in encoders.values():
        e.eval()
    xs, mtr, gtr, a_tr, l_tr = ds.fusion_tensors(splits["train"], stats)
    etr = embed_all(encoders, xs)
    xs, mva, gva, a_va, l_va = ds.fusion_tensors(splits["val"], stats)
    eva = embed_all(encoders, xs)
    model = BodyMapNet()
    ce_a = nn.CrossEntropyLoss(
        weight=class_weights(a_tr, 5), label_smoothing=config.LABEL_SMOOTHING
    )
    ce_l = nn.CrossEntropyLoss(
        weight=class_weights(l_tr, 3), label_smoothing=config.LABEL_SMOOTHING
    )
    loader = DataLoader(
        TensorDataset(etr, mtr, gtr, a_tr, l_tr), batch_size=config.BATCH_SIZE, shuffle=True
    )
    val_gen = torch.Generator().manual_seed(config.RANDOM_SEED)
    val_mask = sample_mask(mva, gen=val_gen)  # fixed partial-data view for validation

    def step(opt, sched):
        total, n = 0.0, 0
        for e, m, g, a, al in loader:
            arch, align, xy = model(e, sample_mask(m), g)
            loss = (
                ce_a(arch, a) + ce_l(align, al) + 0.1 * nn.functional.mse_loss(xy, map_targets(a))
            )
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            total, n = total + loss.item() * len(a), n + len(a)
        return total / n

    def score():
        arch, align, _ = model(eva, val_mask, gva)
        return (
            macro_f1(a_va.tolist(), arch.argmax(1).tolist(), 5)
            + macro_f1(l_va.tolist(), align.argmax(1).tolist(), 3)
        ) / 2

    print(f"\n=== fusion: {len(a_tr)} train / {len(a_va)} val rows ===")
    best = _fit(model, step, score, len(a_tr), "fusion")
    torch.save({"state_dict": model.state_dict(), "val_score": best}, config.CHECKPOINTS["fusion"])
    return model


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=config.BRANCHES + ["fusion"])
    args = ap.parse_args()
    t0 = time.time()
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    os.makedirs(config.CHECKPOINT_DIR, exist_ok=True)

    splits = ds.split_by_user(ds.read_rows())
    stats = ds.compute_stats(splits["train"])
    features.save_impute_stats(stats)
    print("rows:", {k: len(v) for k, v in splits.items()})

    encoders = {}
    for name in config.BRANCHES:
        if args.only in (None, name):
            encoders[name] = train_branch(name, splits, stats)
    if args.only in (None, "fusion"):
        for name in config.BRANCHES:
            if name not in encoders:
                enc = make_branch(name)
                enc.load_state_dict(
                    torch.load(config.CHECKPOINTS[name], map_location="cpu")["state_dict"]
                )
                encoders[name] = enc
        train_fusion(encoders, splits, stats)
    print(f"\nTraining finished in {time.time() - t0:.0f}s. Evaluating on the held-out users...")
    evaluate_all(splits["test"], stats)


if __name__ == "__main__":
    main()
