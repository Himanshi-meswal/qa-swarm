"""Base classes for the swarm.

Agents communicate through a shared Blackboard (a classic blackboard
architecture). In the logical/MVP mode they all share one in-process object;
when you move to a true Docker Swarm, the blackboard's contents become messages
on the transport bus and each agent becomes its own worker. The agent code does
not change — only how the blackboard is read/written.
"""
from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from ..config import settings
from ..ingestion.index import VectorIndex
from ..llm import BaseLLM
from ..schemas import Document, Finding, QAReport, Requirement

if TYPE_CHECKING:
    from ..knowledge_base import KnowledgeBase


@dataclass
class Blackboard:
    llm: BaseLLM
    documents: list[Document] = field(default_factory=list)
    indexes: dict[str, VectorIndex] = field(default_factory=dict)  # doc_id -> index
    requirements: list[Requirement] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    report: QAReport = field(default_factory=QAReport)
    kb: Optional["KnowledgeBase"] = None   # shared documentation knowledge base

    # convenience views ----------------------------------------------------- #
    def deliverables(self) -> list[Document]:
        from ..schemas import DocRole
        return [d for d in self.documents if d.role == DocRole.DELIVERABLE]

    def playbooks(self) -> list[Document]:
        from ..schemas import DocRole
        return [d for d in self.documents if d.role == DocRole.PLAYBOOK]


class Agent(ABC):
    """Every agent has a name and a single async entry point over the board."""

    name: str = "agent"

    @abstractmethod
    async def run(self, bb: Blackboard) -> None:
        ...


async def gather_bounded(coros, limit: int | None = None):
    """Run coroutines concurrently but cap simultaneous in-flight work, so a big
    document doesn't fire 200 LLM calls at once and trip rate limits."""
    sem = asyncio.Semaphore(limit or settings.max_parallel_agents)

    async def _guarded(c):
        async with sem:
            return await c

    return await asyncio.gather(*[_guarded(c) for c in coros])
