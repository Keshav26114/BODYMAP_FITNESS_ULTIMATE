"""
bodymap/web/services/pdf.py: a real, downloadable A4 PDF of one weekly report.

Built with Matplotlib's PDF backend (already a dependency), so it works the
same on every browser and phone instead of relying on the print dialog.
Page 1: header, goal verdict, readings, week-over-week changes, coaching.
Page 2: the charts.
"""

import io
import textwrap

import matplotlib

matplotlib.use("Agg")
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

from bodymap import config, rules  # noqa: E402
from bodymap.web.services import charts  # noqa: E402

A4 = (8.27, 11.69)
_STATUS_COLOUR = {"good": "#16A34A", "mixed": "#D97706", "poor": "#DC2626", "neutral": "#71717A"}
_KIND_COLOUR = {"success": "#16A34A", "warning": "#DC2626", "info": "#2563EB", "tip": "#71717A"}


def _readings(run):
    rows = []
    e, b, f, c, p = (
        run.get(k)
        for k in (
            "exercise_result_json",
            "bmi_result_json",
            "bodyfat_result_json",
            "calorie_result_json",
            "fused_result_json",
        )
    )
    if e:
        rows.append(("Training volume", e["label"], f"{e['confidence']:.0%} confidence"))
    if b:
        rows.append(
            ("BMI", b["label"], f"{b['bmi_value']:.1f}" if b.get("bmi_value") else "model estimate")
        )
    if f:
        rows.append(
            (
                "Body fat",
                f["label"],
                f"{f['bodyfat_value']:.1f}%"
                if f.get("bodyfat_value") is not None
                else "model estimate",
            )
        )
    if c:
        rows.append(
            (
                "Calories",
                c["label"],
                f"{c.get('current_intake') or 0:,.0f} of {c['target_intake']:,} kcal",
            )
        )
    if p:
        rows.append(
            ("Behaviour profile", p["archetype"], f"goal alignment: {p.get('alignment', '-')}")
        )
    return rows


def build_report(user, run, goal, verdict, insights, trends, theme):
    pal = charts.palette({**theme, "dark": False})
    accent = pal["accent"]
    buf = io.BytesIO()
    with charts._LOCK, matplotlib.rc_context({"font.family": charts.FONT}), PdfPages(buf) as pdf:
        # ---------------- page 1 ----------------
        fig = Figure(figsize=A4)
        fig.patches.append(
            FancyBboxPatch(
                (0, 0.93),
                1,
                0.07,
                transform=fig.transFigure,
                color=accent,
                boxstyle="square,pad=0",
                figure=fig,
            )
        )
        fig.text(
            0.06,
            0.958,
            "Bodymap Fitness Ultimate",
            fontsize=17,
            fontweight="bold",
            color="white",
            va="center",
        )
        fig.text(0.94, 0.958, "Weekly report", fontsize=11, color="white", va="center", ha="right")
        week = f"Week of {run.get('week_start') or run['run_at'][:10]}"
        fig.text(
            0.06, 0.895, f"{user['name']}  ·  {user['unique_id']}", fontsize=13, fontweight="bold"
        )
        fig.text(
            0.06,
            0.872,
            f"{week}  ·  Goal: {config.GOAL_LABELS[rules.norm_goal(goal)]}  ·  "
            f"{user['gender']}, {user['age']}",
            fontsize=9,
            color="#52525B",
        )

        y = 0.83
        col = _STATUS_COLOUR.get(verdict["status"], "#71717A")
        fig.patches.append(
            FancyBboxPatch(
                (0.06, y - 0.045),
                0.88,
                0.06,
                transform=fig.transFigure,
                boxstyle="round,pad=0,rounding_size=0.01",
                color=col,
                alpha=0.12,
                figure=fig,
            )
        )
        fig.text(
            0.08,
            y - 0.015,
            textwrap.fill(verdict["message"], 85),
            fontsize=10,
            color=col,
            fontweight="bold",
            va="center",
        )
        y -= 0.09

        fig.text(0.06, y, "Readings", fontsize=12, fontweight="bold")
        y -= 0.03
        for name, label, detail in _readings(run):
            fig.text(0.08, y, name, fontsize=9.5, color="#52525B")
            fig.text(0.38, y, label, fontsize=9.5, fontweight="bold")
            fig.text(0.62, y, detail, fontsize=9.5, color="#52525B")
            y -= 0.026

        if trends:
            y -= 0.015
            fig.text(0.06, y, "Since your previous week", fontsize=12, fontweight="bold")
            y -= 0.03
            for t in trends:
                fig.text(0.08, y, t["label"], fontsize=9.5, color="#52525B")
                fig.text(
                    0.38,
                    y,
                    t["text"],
                    fontsize=9.5,
                    fontweight="bold",
                    color={"good": "#16A34A", "bad": "#DC2626"}.get(t["outcome"], "#18181B"),
                )
                y -= 0.026

        y -= 0.015
        fig.text(0.06, y, "Coaching notes", fontsize=12, fontweight="bold")
        y -= 0.03
        for note in insights:
            if y < 0.08:
                break
            fig.text(
                0.08,
                y,
                note["title"],
                fontsize=9.5,
                fontweight="bold",
                color=_KIND_COLOUR.get(note["type"], "#18181B"),
            )
            y -= 0.02
            for line in textwrap.wrap(note["text"], 100):
                fig.text(0.08, y, line, fontsize=8.5, color="#3F3F46")
                y -= 0.017
            y -= 0.01
        fig.text(
            0.06,
            0.03,
            "Bodymap Fitness Ultimate is a demonstration project, not medical advice.",
            fontsize=7,
            color="#A1A1AA",
        )
        pdf.savefig(fig)

        # ---------------- page 2: charts ----------------
        fig = Figure(figsize=A4)
        fig.text(0.06, 0.96, "Charts", fontsize=14, fontweight="bold")
        slots = iter(
            [
                (0.08, 0.66, 0.84, 0.26),
                (0.08, 0.52, 0.84, 0.10),
                (0.08, 0.38, 0.84, 0.10),
                (0.08, 0.06, 0.40, 0.26),
                (0.54, 0.06, 0.42, 0.28),
            ]
        )
        e, b, f, c, p = (
            run.get(k)
            for k in (
                "exercise_result_json",
                "bmi_result_json",
                "bodyfat_result_json",
                "calorie_result_json",
                "fused_result_json",
            )
        )
        if e:
            charts.draw_exercise(fig.add_axes(next(slots)), e.get("group_scores", {}), pal=pal)
        else:
            next(slots)
        if b and b.get("bmi_value"):
            charts.draw_gauge(
                fig.add_axes(next(slots)),
                b["bmi_value"],
                14,
                42,
                config.BMI_CUTOFFS,
                list(config.BMI_BANDS.values()),
                pal,
                title="BMI",
            )
        else:
            next(slots)
        if f and f.get("bodyfat_value") is not None:
            charts.draw_gauge(
                fig.add_axes(next(slots)),
                f["bodyfat_value"],
                2,
                45,
                rules.bodyfat_cutoffs(user["gender"]),
                list(config.BODYFAT_BANDS.values()),
                pal,
                unit="%",
                title="Body fat",
            )
        else:
            next(slots)
        if c:
            charts.draw_calories(
                fig.add_axes(next(slots)),
                c.get("current_intake"),
                c["maintenance_intake"],
                c["target_intake"],
                pal=pal,
            )
        else:
            next(slots)
        if p:
            charts.draw_profile_map(
                fig.add_axes(next(slots)), p.get("embedding_2d"), p.get("archetype_label"), pal=pal
            )
        pdf.savefig(fig)
    return buf.getvalue()
