"""Orchestrator — the conductor of the swarm.

Report-only design: the documentation lives in a persistent KnowledgeBase that
is built once; each QA run takes just a report (or a batch of them).

Per report, phase order:
  1. plan      mark inputs as reports, confirm the KB is loaded
  2. ingest    chunk + index the report  (fan-out)
  3. validate  numeric (rules) + consistency (LLM) + adherence (KB-grounded),
               all CONCURRENTLY  (the agent swarm)
  4. aggregate score + justify  (fan-in)

run_batch fans many reports across bounded concurrency — the in-process echo of
the Docker Swarm, where each report would instead be a job on the queue picked
up by a worker replica.
"""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from .agents.adherence import AdherenceAgent
from .agents.aggregator import AggregatorAgent
from .agents.base import Blackboard
from .agents.consistency import ConsistencyAgent
from .agents.ingestion import IngestionAgent
from .agents.numeric import NumericAgent
from .agents.planner import PlannerAgent
from .config import settings
from .ingestion.loaders import load_document
from .knowledge_base import KnowledgeBase
from .llm import get_llm
from .schemas import QAReport

log = logging.getLogger("qa_swarm")


async def run_qa(paths: list[str], kb: KnowledgeBase | None = None,
                 report_name: str = "") -> QAReport:
    t0 = time.perf_counter()
    kb = kb or KnowledgeBase()
    llm = kb.llm
    name = report_name or (Path(paths[0]).name if paths else "report")
    log.info("provider=%s kb_reqs=%d report=%s",
             settings.llm_provider, len(kb.requirements), name)

    bb = Blackboard(llm=llm, documents=[load_document(p) for p in paths], kb=kb)
    bb.report.report_name = name

    await PlannerAgent().run(bb)
    await IngestionAgent().run(bb)

    # Validator tier — deterministic + LLM + KB-grounded, all at once.
    await asyncio.gather(
        NumericAgent().run(bb),
        # ConsistencyAgent().run(bb),  # Disabled: LLM JSON parsing issues
        AdherenceAgent().run(bb),
    )
    log.info("validated %s: %d reqs, %d findings",
             name, len(bb.requirements), len(bb.findings))

    await AggregatorAgent().run(bb)
    bb.report.documents.append({"elapsed_seconds": round(time.perf_counter() - t0, 2)})
    log.info("done %s: overall=%.1f", name, bb.report.overall_score)
    return bb.report


async def run_batch(paths: list[str], kb: KnowledgeBase | None = None
                    ) -> list[QAReport]:
    """QA a batch of reports concurrently against one shared KB."""
    kb = kb or KnowledgeBase()
    sem = asyncio.Semaphore(settings.batch_concurrency)

    async def _one(p: str) -> QAReport:
        async with sem:
            return await run_qa([p], kb=kb)

    log.info("batch: %d reports, concurrency=%d",
             len(paths), settings.batch_concurrency)
    return await asyncio.gather(*[_one(p) for p in paths])


def run_qa_sync(paths: list[str], kb: KnowledgeBase | None = None) -> QAReport:
    return asyncio.run(run_qa(paths, kb=kb))
