"""
bodymap/ml/models.py: the 4 branch encoders and the fusion model.

Branch encoder (one per test): a small residual MLP with LayerNorm + GELU
that maps that test's feature vector to a 32-d embedding, plus a
classification head. forward() returns (logits, embedding).

BodyMapNet (fusion): a 2-layer Transformer over one token per branch, a goal
token and a [CLS] token. A branch that wasn't tested is replaced by its own
learned "missing" token, so "not measured" is a signal rather than a zero.
Two heads read the [CLS] token:
  archetype  - which of 5 body/behaviour profiles this looks like
  alignment  - whether the week is Off track / Mixed / On track FOR THE GOAL
A third head projects the goal-free mean of the branch tokens to 2-D for the
profile map, so the map doesn't move just because the goal changed.
"""

import torch
import torch.nn as nn

from bodymap import config, features


class ResidualBlock(nn.Module):
    def __init__(self, dim, dropout):
        super().__init__()
        self.net = nn.Sequential(
            nn.LayerNorm(dim),
            nn.Linear(dim, dim),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(dim, dim),
        )

    def forward(self, x):
        return x + self.net(x)


class BranchEncoder(nn.Module):
    def __init__(
        self,
        input_dim,
        num_classes,
        hidden=config.HIDDEN_DIM,
        embed_dim=config.EMBED_DIM,
        dropout=0.1,
    ):
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Linear(input_dim, hidden),
            nn.GELU(),
            ResidualBlock(hidden, dropout),
            ResidualBlock(hidden, dropout),
            nn.LayerNorm(hidden),
            nn.Linear(hidden, embed_dim),
            nn.LayerNorm(embed_dim),
        )
        self.head = nn.Sequential(nn.GELU(), nn.Dropout(dropout), nn.Linear(embed_dim, num_classes))

    def forward(self, x):
        emb = self.encoder(x)
        return self.head(emb), emb


NUM_CLASSES = {
    "exercise": len(config.TRAINING_ADEQUACY),
    "bmi": len(config.BMI_BANDS),
    "bodyfat": len(config.BODYFAT_BANDS),
    "calories": len(config.CALORIE_BANDS),
}


def make_branch(name):
    return BranchEncoder(features.input_dim(name), NUM_CLASSES[name])


class BodyMapNet(nn.Module):
    BRANCH_ORDER = config.BRANCHES

    def __init__(
        self,
        embed_dim=config.EMBED_DIM,
        heads=config.NUM_ATTENTION_HEADS,
        layers=config.FUSION_LAYERS,
        dropout=0.1,
    ):
        super().__init__()
        n = len(self.BRANCH_ORDER)
        self.missing = nn.Parameter(torch.randn(n, embed_dim) * 0.02)
        self.type_embed = nn.Parameter(
            torch.randn(n + 2, embed_dim) * 0.02
        )  # branches + goal + cls
        self.cls = nn.Parameter(torch.zeros(1, 1, embed_dim))
        self.goal_proj = nn.Linear(len(config.BODY_GOALS), embed_dim)
        layer = nn.TransformerEncoderLayer(
            embed_dim,
            heads,
            dim_feedforward=embed_dim * 4,
            dropout=dropout,
            batch_first=True,
            norm_first=True,
        )
        self.transformer = nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)
        self.norm = nn.LayerNorm(embed_dim)
        self.archetype_head = nn.Linear(embed_dim, len(config.ARCHETYPES))
        self.alignment_head = nn.Linear(embed_dim, len(config.ALIGNMENT_BANDS))
        self.map_head = nn.Sequential(nn.LayerNorm(embed_dim), nn.Linear(embed_dim, 2))

    def forward(self, emb, mask, goal_onehot):
        """
        emb:  (B, 4, D) branch embeddings in BRANCH_ORDER (any value where missing)
        mask: (B, 4) bool, True where the branch was measured
        goal_onehot: (B, 4)
        Returns (archetype_logits, alignment_logits, map_xy).
        """
        b = emb.shape[0]
        tokens = torch.where(mask.unsqueeze(-1), emb, self.missing.unsqueeze(0).expand(b, -1, -1))
        map_xy = self.map_head(tokens.mean(dim=1))
        goal = self.goal_proj(goal_onehot).unsqueeze(1)
        seq = torch.cat([self.cls.expand(b, -1, -1), tokens, goal], dim=1)
        seq = seq + torch.cat([self.type_embed[-1:], self.type_embed[:-1]]).unsqueeze(0)
        out = self.norm(self.transformer(seq)[:, 0])
        return self.archetype_head(out), self.alignment_head(out), map_xy
