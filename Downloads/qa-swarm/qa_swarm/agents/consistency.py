"""Consistency validator.

Two-step (map then reduce):
  1. map    — extract atomic claims from each chunk of the deliverable (parallel)
  2. reduce — look across all claims for contradictions / numeric mismatches

This is intra-document QA: does the deliverable disagree with itself?

NOTE: Re-enabled with OpenRouter (high quota). With Gemini free tier (5 req/min),
disable by returning early to save quota for adherence checks.
"""
from __future__ import annotations

from .base import Agent, Blackboard, gather_bounded
from ..schemas import Finding

_EXTRACT_CLAIMS = """Extract atomic, fact-based claims from this chunk.
Each claim should be a single testable statement (e.g., "Q2 revenue was $500M").
Return as JSON only:
{"claims": [
  {"claim_id": "C1", "text": "...", "type": "numeric|factual|temporal"}
]}"""

_FIND_CONTRADICTIONS = """Analyze these claims for contradictions.
Look for:
1. Numeric conflicts (same metric, different values)
2. Logical contradictions (conflicting statements)
3. Temporal inconsistencies (dates out of order)

Return JSON only:
{"contradictions": [
  {"claim1": "C1", "claim2": "C5", "type": "numeric|logic|temporal",
   "explanation": "C1 says X, but C5 says Y"}
]}"""


class ConsistencyAgent(Agent):
    name = "consistency"

    async def run(self, bb: Blackboard) -> None:
        """Check for internal contradictions within the report."""
        if not bb.documents:
            return

        # Extract claims from each chunk
        all_claims = []
        for doc in bb.documents:
            for chunk in doc.chunks:
                claims = await self._extract_claims(bb, chunk.text)
                for c in claims:
                    c["doc_id"] = doc.doc_id
                    all_claims.append(c)

        if not all_claims:
            return

        # Find contradictions across all claims
        findings = await self._find_contradictions(bb, all_claims)
        bb.findings.extend(findings)

    async def _extract_claims(self, bb: Blackboard, text: str) -> list[dict]:
        """Extract claims from a text chunk."""
        out = await bb.llm.chat_json(
            _EXTRACT_CLAIMS + f"\n\nChunk:\n{text[:2000]}",
            task="extract_claims",
        )
        return out.get("claims", [])

    async def _find_contradictions(self, bb: Blackboard, claims: list[dict]) -> list[Finding]:
        """Find contradictions between claims."""
        prompt = _FIND_CONTRADICTIONS + "\n\nClaims:\n"
        for c in claims[:30]:  # Limit to first 30 to keep prompt size reasonable
            prompt += f"- {c['claim_id']}: {c['text']}\n"

        out = await bb.llm.chat_json(prompt, task="find_contradictions")
        findings = []

        for contra in out.get("contradictions", []):
            findings.append(Finding(
                finding_id=f"CONS-{contra.get('claim1', 'XX')}-{contra.get('claim2', 'XX')}",
                agent=self.name,
                kind="consistency",
                severity="major" if contra.get("type") == "numeric" else "minor",
                verdict="fail",
                title=f"Potential {contra.get('type', 'logic')} contradiction",
                explanation=contra.get("explanation", ""),
                evidence=[],
                locations=[],
            ))

        return findings
