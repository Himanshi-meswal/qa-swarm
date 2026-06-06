"""Shared data contracts that flow between agents in the swarm.

Everything an agent produces or consumes is one of these models. Keeping the
contracts in one place is what lets you later move an agent into its own
container without changing the message format on the wire.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #
class DocRole(str, Enum):
    PLAYBOOK = "playbook"      # the standard / process the deliverable must follow
    DELIVERABLE = "deliverable"  # the BAU report / output being QA'd
    UNKNOWN = "unknown"


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    text: str
    # 1-based page number when known (PDF), else None (DOCX paragraphs).
    page: Optional[int] = None
    order: int = 0
    source: str = ""   # human-readable origin, e.g. "Revenue SOP" (used by the KB)


class Document(BaseModel):
    doc_id: str
    filename: str
    role: DocRole = DocRole.UNKNOWN
    text: str = ""
    chunks: list[Chunk] = Field(default_factory=list)
    n_pages: Optional[int] = None


# --------------------------------------------------------------------------- #
# Findings (output of validators)
# --------------------------------------------------------------------------- #
Severity = Literal["critical", "major", "minor", "info"]
Verdict = Literal["pass", "partial", "fail"]


class Finding(BaseModel):
    """A single QA issue or check result."""
    finding_id: str
    agent: str                      # which validator produced it
    kind: Literal["consistency", "adherence"]
    severity: Severity = "minor"
    verdict: Verdict = "fail"
    title: str
    explanation: str                # natural-language justification
    evidence: list[str] = Field(default_factory=list)  # quoted/located snippets
    locations: list[str] = Field(default_factory=list)  # e.g. "report p.3"
    requirement_id: Optional[str] = None  # set for adherence findings
    source: str = ""  # governing clause cited, e.g. "Revenue SOP — Approvals"
    decided_by: Literal["llm", "rule"] = "llm"  # rule = deterministic check


class Requirement(BaseModel):
    """One checkable requirement extracted from the documentation corpus."""
    requirement_id: str
    text: str
    category: str = "general"
    severity: Severity = "major"
    source: str = ""   # documentation it came from, e.g. "Revenue SOP — Approvals"
    numeric: bool = False  # True if it encodes a checkable threshold / tolerance


# --------------------------------------------------------------------------- #
# Scoring + final report
# --------------------------------------------------------------------------- #
class DimensionScore(BaseModel):
    name: str            # "consistency" | "adherence"
    score: float         # 0-100
    n_checks: int = 0
    n_pass: int = 0
    n_issues: int = 0


class QAReport(BaseModel):
    report_name: str = ""               # which report this QA run covers
    overall_score: float = 0.0          # 0-100
    dimension_scores: list[DimensionScore] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list)
    summary: str = ""                   # NL justification of the verdict
    recommendations: list[str] = Field(default_factory=list)
    documents: list[dict[str, Any]] = Field(default_factory=list)  # light metadata

    def issues(self) -> list[Finding]:
        return [f for f in self.findings if f.verdict != "pass"]


# --------------------------------------------------------------------------- #
# Agent messaging (the swarm transport layer speaks in these)
# --------------------------------------------------------------------------- #
class Task(BaseModel):
    """A unit of work handed to an agent. Topic decides which agent picks it up."""
    task_id: str
    topic: str
    payload: dict[str, Any] = Field(default_factory=dict)


class Result(BaseModel):
    task_id: str
    agent: str
    ok: bool = True
    payload: dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
