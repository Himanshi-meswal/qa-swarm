"""Adherence validator (report vs documentation).

Requirements come from the shared knowledge base, not an uploaded playbook. For
each requirement the agent:
  1. retrieves the governing clause from the KB  (for grounding + citation)
  2. retrieves the relevant excerpts from the *report* being reviewed  (RAG)
  3. judges pass / partial / fail, citing both

Per-requirement checks fan out in parallel — the most swarm-like tier.
"""
from __future__ import annotations

from .base import Agent, Blackboard, gather_bounded
from ..config import settings
from ..schemas import Finding, Requirement

_CHECK_BATCH = """Batch check: decide whether a report satisfies MULTIPLE requirements.
For each requirement, judge based on the evidence shown.

Requirements and evidence:
{batch}

For each requirement, judge:
  pass    — clearly satisfied, with supporting evidence in the report
  partial — partially addressed or ambiguous
  fail    — not addressed or contradicted

Return JSON only:
{{"results": [
  {{"requirement_id": "R001", "verdict": "pass|partial|fail",
    "explanation": "one or two sentences",
    "evidence": ["snippet"]}}
]}}"""


class AdherenceAgent(Agent):
    name = "adherence"

    async def run(self, bb: Blackboard) -> None:
        if bb.kb is None or not bb.kb.is_built():
            return
        bb.requirements = list(bb.kb.requirements)
        reports = bb.deliverables()
        if not reports:
            return

        # Batch requirements to reduce LLM calls (fits in 20 req/day quota)
        # Check ~5 requirements per batch to stay under Gemini free tier limits
        batch_size = 5
        for report in reports:
            for i in range(0, len(bb.requirements), batch_size):
                batch = bb.requirements[i:i + batch_size]
                await self._check_batch(bb, batch, report)

    async def _check_batch(self, bb: Blackboard, reqs: list[Requirement], report) -> None:
        index = bb.indexes.get(report.doc_id)

        # Gather evidence for all requirements at once
        batch_items = []
        evidence_map = {}

        for req in reqs:
            clause_chunks = await bb.kb.grounding(req.text, k=1)
            clause = clause_chunks[0].text if clause_chunks else req.text
            cite = (clause_chunks[0].source if clause_chunks and clause_chunks[0].source
                    else req.source)

            chunks = await index.search(req.text, k=settings.top_k) if index else []
            context = "\n---\n".join(c.text for c in chunks)
            locations = sorted({f"{report.filename} p.{c.page}"
                                for c in chunks if c.page}) or [report.filename]

            batch_items.append(
                f"Requirement ({req.requirement_id}, {req.source}):\n"
                f"{req.text}\n\n"
                f"Clause: {clause[:400]}\n\n"
                f"Report excerpts: {context or '(nothing found)'}"
            )
            evidence_map[req.requirement_id] = (req, cite, locations)

        # Single LLM call for batch
        out = await bb.llm.chat_json(
            _CHECK_BATCH.format(batch="\n---\n".join(batch_items)),
            task="check_requirements_batch",
        )

        # Process results
        for result in out.get("results", []):
            req_id = result.get("requirement_id")
            if req_id not in evidence_map:
                continue
            req, cite, locations = evidence_map[req_id]
            verdict = result.get("verdict", "fail")
            bb.findings.append(Finding(
                finding_id=f"ADH-{req_id}-{report.doc_id}",
                agent=self.name,
                kind="adherence",
                severity=req.severity,
                verdict=verdict if verdict in ("pass", "partial", "fail") else "fail",
                title=f"[{req.category}] {req.text[:80]}",
                explanation=result.get("explanation", ""),
                evidence=result.get("evidence", []) or [],
                locations=locations,
                requirement_id=req_id,
                source=cite,
            ))
