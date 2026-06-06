"""Deterministic numeric reconciliation.

Rules decide, the LLM only narrates. Models are unreliable at arithmetic, so the
"do the numbers add up / stay within limits" checks are pure Python and fully
reproducible. These emit consistency findings tagged decided_by="rule".

Current check: stated total vs the sum of an itemised list immediately above it.
This catches the classic planted error (summary total 4,820,000 while the parts
sum to 4,640,000).
"""
from __future__ import annotations

import re

from .base import Agent, Blackboard
from ..schemas import Finding

_LABEL_NUM = re.compile(
    r"(?P<label>[A-Za-z][A-Za-z /&-]{2,40}?)\s*[:=]\s*[£$€]?\s*"
    r"(?P<num>\d[\d,]*(?:\.\d+)?)"
)
_TOTAL_WORDS = ("total", "sum", "overall", "grand total", "net", "aggregate")


def _to_float(s: str) -> float:
    return float(s.replace(",", ""))


def reconcile_totals(text: str, tol: float = 0.01) -> list[dict]:
    """Find 'Total: N' lines and compare against the sum of the itemised list
    (lines starting with - or *) that immediately precedes them."""
    lines = text.splitlines()
    findings: list[dict] = []
    pending_items: list[tuple[str, float]] = []

    for line in lines:
        stripped = line.strip()
        m = _LABEL_NUM.search(stripped)
        is_item = bool(re.match(r"^[-*\u2022]", stripped))

        if m and is_item:
            pending_items.append((m.group("label").strip(), _to_float(m.group("num"))))
            continue

        if m and any(w in m.group("label").lower() for w in _TOTAL_WORDS):
            stated = _to_float(m.group("num"))
            if pending_items:
                summed = sum(v for _, v in pending_items)
                if abs(summed - stated) > max(tol, tol * stated):
                    parts = ", ".join(f"{lbl} {val:,.0f}" for lbl, val in pending_items)
                    findings.append({
                        "title": f"Total does not match sum of parts "
                                 f"({m.group('label').strip()})",
                        "severity": "critical",
                        "explanation": (
                            f"Stated total is {stated:,.0f} but the itemised parts "
                            f"sum to {summed:,.0f} (difference {stated - summed:,.0f}). "
                            f"Parts: {parts}."
                        ),
                        "evidence": [stripped, f"sum of parts = {summed:,.0f}"],
                    })
            pending_items = []
        elif stripped and not is_item:
            # A non-item, non-total line breaks the current list grouping.
            if not m:
                pending_items = []
    return findings


def duplicate_value_conflicts(text: str) -> list[dict]:
    """Same labelled quantity stated with two different numbers."""
    seen: dict[str, float] = {}
    findings: list[dict] = []
    for m in _LABEL_NUM.finditer(text):
        label = m.group("label").strip().lower()
        if not any(w in label for w in _TOTAL_WORDS) and len(label) < 4:
            continue
        val = _to_float(m.group("num"))
        if label in seen and abs(seen[label] - val) > 0.01:
            findings.append({
                "title": f"Conflicting values for '{label}'",
                "severity": "major",
                "explanation": (
                    f"'{label}' is stated as both {seen[label]:,.0f} and "
                    f"{val:,.0f} in the same report."
                ),
                "evidence": [m.group(0).strip()],
            })
        else:
            seen[label] = val
    return findings


class NumericAgent(Agent):
    """Deterministic arithmetic checker. No LLM calls."""
    name = "numeric"

    async def run(self, bb: Blackboard) -> None:
        for doc in bb.deliverables():
            raw = [*reconcile_totals(doc.text), *duplicate_value_conflicts(doc.text)]
            for i, f in enumerate(raw):
                bb.findings.append(Finding(
                    finding_id=f"NUM-{doc.doc_id}-{i+1:02d}",
                    agent=self.name,
                    kind="consistency",
                    severity=f.get("severity", "major"),
                    verdict="fail",
                    title=f["title"],
                    explanation=f["explanation"],
                    evidence=f.get("evidence", []),
                    locations=[doc.filename],
                    decided_by="rule",
                ))
