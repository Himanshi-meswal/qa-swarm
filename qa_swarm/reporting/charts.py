"""Visuals for the justification layer.

Renders matplotlib figures to base64 PNGs so they embed directly in the HTML
report with no external files. Uses the non-interactive Agg backend (safe in
containers / headless Cloud Run).
"""
from __future__ import annotations

import base64
import io
from collections import Counter, defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from ..schemas import QAReport  # noqa: E402

_OK = "#1D9E75"
_WARN = "#EF9F27"
_BAD = "#E24B4A"
_MUTE = "#888780"


def _b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=120, bbox_inches="tight",
                facecolor="white")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _score_color(score: float) -> str:
    return _OK if score >= 80 else (_WARN if score >= 60 else _BAD)


def gauge(report: QAReport) -> str:
    score = report.overall_score
    fig, ax = plt.subplots(figsize=(3.4, 3.4), subplot_kw={"aspect": "equal"})
    ax.pie([score, 100 - score], startangle=90, counterclock=False,
           colors=[_score_color(score), "#EDEBE3"],
           wedgeprops={"width": 0.32, "edgecolor": "white"})
    ax.text(0, 0, f"{score:.0f}", ha="center", va="center",
            fontsize=34, fontweight="bold", color=_score_color(score))
    ax.text(0, -0.32, "overall / 100", ha="center", va="center",
            fontsize=10, color=_MUTE)
    return _b64(fig)


def dimensions(report: QAReport) -> str:
    dims = [d for d in report.dimension_scores]
    fig, ax = plt.subplots(figsize=(5.2, 2.4))
    names = [d.name.title() for d in dims]
    scores = [d.score for d in dims]
    bars = ax.barh(names, scores, color=[_score_color(s) for s in scores],
                   height=0.5)
    ax.set_xlim(0, 100)
    ax.bar_label(bars, fmt="%.0f", padding=4, fontsize=10)
    ax.set_xlabel("score / 100", fontsize=9, color=_MUTE)
    ax.invert_yaxis()
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return _b64(fig)


def severity(report: QAReport) -> str:
    counts = Counter(f.severity for f in report.issues())
    order = ["critical", "major", "minor", "info"]
    labels = [s for s in order if counts.get(s)]
    fig, ax = plt.subplots(figsize=(5.2, 2.2))
    if not labels:
        ax.text(0.5, 0.5, "No issues found", ha="center", va="center",
                fontsize=13, color=_OK, transform=ax.transAxes)
        ax.axis("off")
        return _b64(fig)
    vals = [counts[s] for s in labels]
    cmap = {"critical": _BAD, "major": "#D85A30", "minor": _WARN, "info": _MUTE}
    bars = ax.bar(labels, vals, color=[cmap[s] for s in labels], width=0.55)
    ax.bar_label(bars, fontsize=10)
    ax.set_ylabel("issues", fontsize=9, color=_MUTE)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return _b64(fig)


def adherence_by_category(report: QAReport) -> str:
    by_cat: dict[str, Counter] = defaultdict(Counter)
    for f in report.findings:
        if f.kind != "adherence":
            continue
        cat = (f.title.split("]")[0].strip("[")
               if f.title.startswith("[") else "general")
        by_cat[cat][f.verdict] += 1
    fig, ax = plt.subplots(figsize=(5.2, 2.6))
    if not by_cat:
        ax.text(0.5, 0.5, "No documentation checks run", ha="center", va="center",
                fontsize=12, color=_MUTE, transform=ax.transAxes)
        ax.axis("off")
        return _b64(fig)
    cats = list(by_cat)
    p = [by_cat[c]["pass"] for c in cats]
    pa = [by_cat[c]["partial"] for c in cats]
    fa = [by_cat[c]["fail"] for c in cats]
    ax.barh(cats, p, color=_OK, label="pass")
    ax.barh(cats, pa, left=p, color=_WARN, label="partial")
    ax.barh(cats, fa, left=[a + b for a, b in zip(p, pa)], color=_BAD,
            label="fail")
    ax.set_xlabel("requirements", fontsize=9, color=_MUTE)
    ax.legend(fontsize=8, ncol=3, loc="upper center",
              bbox_to_anchor=(0.5, 1.18), frameon=False)
    ax.invert_yaxis()
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return _b64(fig)


def all_charts(report: QAReport) -> dict[str, str]:
    return {
        "gauge": gauge(report),
        "dimensions": dimensions(report),
        "severity": severity(report),
        "adherence": adherence_by_category(report),
    }
