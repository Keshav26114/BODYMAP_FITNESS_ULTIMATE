"""
bodymap/web/services/charts.py: Matplotlib charts, coloured with the viewer's
theme. Each draw_* function paints onto an Axes, so the same drawing code
feeds both the web page (PNG) and the downloadable PDF report.
"""

import base64
import io
import math
import threading

import matplotlib

matplotlib.use("Agg")
import matplotlib.ticker  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch  # noqa: E402

from bodymap import config  # noqa: E402

_LOCK = threading.Lock()  # Matplotlib's font cache isn't thread-safe
FONT = ["DejaVu Sans"]


def palette(theme):
    """Chart colours from a theme dict (see web/themes.py)."""
    dark = theme.get("dark", False)
    return {
        "accent": theme["accent"],
        "accent2": theme["accent2"],
        "ink": "#F1F0EC" if dark else "#191917",
        "muted": "#96948B" if dark else "#706E66",
        "grid": "#3C3B37" if dark else "#E2E0D9",
        "bg": "#1A1A18" if dark else "#FFFFFF",
        "good": "#2E9E57",
        "warn": "#C9781A",
        "bad": "#C2281F",
    }


def _style(ax, pal):
    ax.set_facecolor(pal["bg"])
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(pal["grid"])
    ax.tick_params(colors=pal["muted"], labelsize=8)


def draw_exercise(ax, group_scores, pal):
    groups = config.EXERCISE_GROUPS[::-1]
    vals = [group_scores.get(g, 0.0) for g in groups]
    colors = [
        pal["muted"]
        if v == 0
        else pal["warn"]
        if v < 0.5
        else pal["bad"]
        if v > 1.5
        else pal["accent"]
        for v in vals
    ]
    ax.barh(groups, [min(v, 2.0) for v in vals], color=colors, height=0.62)
    ax.axvline(1.0, color=pal["ink"], lw=1, ls=(0, (3, 3)))
    ax.text(1.0, len(groups) - 0.35, "weekly baseline", color=pal["muted"], fontsize=7, ha="center")
    for i, v in enumerate(vals):
        ax.text(min(v, 2.0) + 0.03, i, f"{v:.0%}", va="center", fontsize=7, color=pal["ink"])
    ax.set_xlim(0, 2.25)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    _style(ax, pal)
    ax.tick_params(axis="y", colors=pal["ink"], labelsize=8)


def draw_gauge(ax, value, lo, hi, cutoffs, names, pal, unit="", title=""):
    edges = [lo] + list(cutoffs) + [hi]
    shades = [pal["warn"], pal["good"], pal["warn"], pal["bad"], pal["bad"]]
    if len(names) == 5:
        shades = [pal["warn"], pal["good"], pal["good"], pal["warn"], pal["bad"]]
    for i, name in enumerate(names):
        a, b = edges[i], edges[i + 1]
        ax.add_patch(
            FancyBboxPatch(
                (a, 0.35),
                b - a,
                0.3,
                boxstyle="round,pad=0,rounding_size=0.08",
                color=shades[i],
                alpha=0.85,
                lw=0,
            )
        )
        ax.text((a + b) / 2, 0.12, name, ha="center", va="center", fontsize=7, color=pal["muted"])
    for c in cutoffs:
        ax.text(c, 0.78, f"{c:g}", ha="center", fontsize=7, color=pal["muted"])
    if value is not None:
        v = min(max(value, lo), hi)
        ax.plot([v, v], [0.28, 0.72], color=pal["ink"], lw=3, solid_capstyle="round")
        ax.text(
            v,
            0.95,
            f"{value:.1f}{unit}",
            ha="center",
            fontsize=10,
            fontweight="bold",
            color=pal["ink"],
        )
    ax.set_xlim(lo, hi)
    ax.set_ylim(0, 1.1)
    ax.axis("off")
    if title:
        ax.set_title(title, loc="left", fontsize=9, color=pal["ink"], fontweight="bold")


def draw_calories(ax, current, maintenance, target, pal):
    labels, vals, cols = (
        ["Maintenance", "Your target", "You ate"],
        [maintenance, target, current or 0],
        [pal["grid"], pal["muted"], pal["accent"]],
    )
    bars = ax.bar(labels, vals, color=cols, width=0.6)
    for bar, v in zip(bars, vals):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            v,
            f"{v:,.0f}",
            ha="center",
            va="bottom",
            fontsize=8,
            color=pal["ink"],
            fontweight="bold",
        )
    ax.axhspan(target * 0.9, target * 1.1, color=pal["good"], alpha=0.12, lw=0)
    ax.set_ylabel("kcal / day", fontsize=8, color=pal["muted"])
    ax.set_ylim(0, max(vals) * 1.18)
    _style(ax, pal)
    ax.tick_params(axis="x", colors=pal["ink"])


def draw_profile_map(ax, xy, label_idx, pal, radius=3.0):
    """The 5 archetypes on a circle, with the member's position."""
    n = len(config.ARCHETYPES)
    ax.add_patch(Circle((0, 0), radius, fill=False, ec=pal["grid"], lw=1, ls=(0, (2, 3))))
    for i, name in config.ARCHETYPES.items():
        ang = math.radians(90 + i * 360 / n)
        cx, cy = radius * math.cos(ang), radius * math.sin(ang)
        on = i == label_idx
        ax.add_patch(
            Circle(
                (cx, cy), 0.62 if on else 0.45, color=pal["accent"] if on else pal["grid"], zorder=2
            )
        )
        ax.text(
            cx * 1.38,
            cy * 1.38,
            name,
            ha="center",
            va="center",
            fontsize=7.5,
            color=pal["ink"] if on else pal["muted"],
            fontweight="bold" if on else "normal",
        )
    if xy:
        # The model was trained toward targets at angle i*72 deg; rotate by 90 deg to match the drawing.
        x, y = xy
        rx, ry = -y, x
        ax.plot([0, rx], [0, ry], color=pal["accent2"], lw=1, alpha=0.6)
        ax.scatter(
            [rx], [ry], s=170, marker="*", color=pal["accent2"], edgecolor=pal["bg"], zorder=5
        )
        ax.text(
            rx,
            ry - 0.62,
            "You",
            ha="center",
            fontsize=8,
            fontweight="bold",
            color=pal["accent2"],
            zorder=5,
        )
    ax.set_xlim(-5.2, 5.2)
    ax.set_ylim(-5.0, 5.0)
    ax.set_aspect("equal")
    ax.axis("off")


def draw_history(ax, weeks, pal):
    """Weight and body-fat trend over logged weeks (oldest -> newest)."""
    weeks = list(reversed(weeks))
    xs = [w["week_start"][5:] for w in weeks]
    wt = [(w.get("bmi_result_json") or {}).get("weight_kg") for w in weeks]
    bf = [(w.get("bodyfat_result_json") or {}).get("bodyfat_value") for w in weeks]
    pts = [(x, v) for x, v in zip(xs, wt) if v]
    if pts:
        ax.plot(*zip(*pts), color=pal["accent"], lw=2.2, marker="o", ms=4, label="Weight (kg)")
    ax2 = ax.twinx()
    pts = [(x, v) for x, v in zip(xs, bf) if v is not None]
    if pts:
        ax2.plot(*zip(*pts), color=pal["accent2"], lw=2.2, marker="s", ms=4, label="Body fat (%)")
    _style(ax, pal)
    _style(ax2, pal)
    ax2.spines["right"].set_visible(True)
    ax2.spines["right"].set_color(pal["grid"])
    ax.tick_params(axis="x", rotation=45)
    lines = ax.get_lines() + ax2.get_lines()
    if lines:
        ax.legend(
            lines,
            [ln.get_label() for ln in lines],
            fontsize=7,
            frameon=False,
            labelcolor=pal["ink"],
            loc="upper left",
        )


def png(draw, size, pal, *args, **kwargs):
    """Render one draw_* function to a base64 PNG for an <img> tag."""
    with _LOCK, matplotlib.rc_context({"font.family": FONT}):
        fig = Figure(figsize=size, dpi=130, facecolor=pal["bg"])
        draw(fig.add_subplot(), *args, pal=pal, **kwargs)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor=pal["bg"])
    return base64.b64encode(buf.getvalue()).decode("ascii")
