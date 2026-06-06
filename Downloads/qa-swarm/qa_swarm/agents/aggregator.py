"""Aggregator / justifier agent.

Fan-in: collects every finding, turns them into transparent numeric scores, and
asks the model for a natural-language justification of the verdict. Scoring is
deterministic and explainable (no black-box number) — the LLM only narrates.
"""
from __future__ import annotations

from .base import Agent, Blackboard
from ..schemas import DimensionScore, Finding

_SEVERITY_WEIGHT = {"critical": 3.0, "major": 2.0, "minor": 1.0, "info": 0.5}
_VERDICT_VALUE = {"pass": 1.0, "partial": 0.5, "fail": 0.0}
_CONS_PENALTY = {"critical": 25.0, "major": 12.0, "minor": 5.0, "info": 1.0}

_JUSTIFY = """You are writing the executive summary for a QA review.

Overall score: {overall:.0f}/100
Consistency score: {cons:.0f}/100 ({n_cons} issue(s))
Documentation adherence: {adh:.0f}/100 ({n_pass}/{n_req} requirements passed)

Key findings:
{findings}

Write a concise, professional justification (4-6 sentences) explaining what the
scores mean and the most important issues. Then give specific, actionable
recommendations.

Return JSON only:
{{"summary": "...", "recommendations": ["...", "..."]}}"""


class AggregatorAgent(Agent):
    name = "aggregator"

    async def run(self, bb: Blackboard) -> None:
        adh = [f for f in bb.findings if f.kind == "adherence"]
        cons = [f for f in bb.findings if f.kind == "consistency"]

        adh_score = self._adherence_score(adh)
        cons_score = self._consistency_score(cons)
        n_pass = sum(1 for f in adh if f.verdict == "pass")

        dims = [
            DimensionScore(name="consistency", score=cons_score,
                           n_checks=len(cons), n_pass=0, n_issues=len(cons)),
            DimensionScore(name="adherence", score=adh_score,
                           n_checks=len(adh), n_pass=n_pass,
                           n_issues=len(adh) - n_pass),
        ]
        present = [d.score for d in dims if d.n_checks > 0] or [100.0]
        overall = sum(present) / len(present)

        nl = await self._justify(bb, overall, cons_score, adh_score,
                                 len(cons), n_pass, len(adh), bb.findings)

        bb.report.overall_score = round(overall, 1)
        bb.report.dimension_scores = dims
        bb.report.findings = bb.findings
        bb.report.requirements = bb.requirements
        bb.report.summary = nl.get("summary", "")
        bb.report.recommendations = nl.get("recommendations", [])
        bb.report.documents = [
            {"filename": d.filename, "role": d.role.value,
             "pages": d.n_pages, "chunks": len(d.chunks)}
            for d in bb.documents
        ]

    @staticmethod
    def _adherence_score(findings: list[Finding]) -> float:
        if not findings:
            return 100.0
        num = den = 0.0
        for f in findings:
            w = _SEVERITY_WEIGHT.get(f.severity, 1.0)
            num += w * _VERDICT_VALUE.get(f.verdict, 0.0)
            den += w
        return round(100.0 * num / den, 1) if den else 100.0

    @staticmethod
    def _consistency_score(findings: list[Finding]) -> float:
        score = 100.0
        for f in findings:
            score -= _CONS_PENALTY.get(f.severity, 5.0)
        return round(max(score, 0.0), 1)

    async def _justify(self, bb, overall, cons, adh, n_cons, n_pass, n_req,
                        findings) -> dict:
        top = sorted(
            [f for f in findings if f.verdict != "pass"],
            key=lambda f: _SEVERITY_WEIGHT.get(f.severity, 0), reverse=True,
        )[:8]
        lines = [
            f"- ({f.severity}/{f.kind}) {f.title}: {f.explanation[:160]}"
            for f in top
        ] or ["- No issues found."]
        prompt = _JUSTIFY.format(
            overall=overall, cons=cons, adh=adh, n_cons=n_cons,
            n_pass=n_pass, n_req=n_req, findings="\n".join(lines),
        )
        return await bb.llm.chat_json(prompt, task="justify")
