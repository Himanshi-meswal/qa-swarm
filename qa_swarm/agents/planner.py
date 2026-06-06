"""Planner agent.

In the report-only design there is no playbook to classify — every input is a
report to be reviewed. The planner marks inputs as deliverables and confirms the
knowledge base is available, so the validators know what corpus to check
against. (It stays a distinct agent because it's the natural place to later add
report-type routing, e.g. send a finance report at finance-specific SOPs.)
"""
from __future__ import annotations

import logging

from .base import Agent, Blackboard
from ..schemas import DocRole

log = logging.getLogger("qa_swarm.planner")


class PlannerAgent(Agent):
    name = "planner"

    async def run(self, bb: Blackboard) -> None:
        for d in bb.documents:
            d.role = DocRole.DELIVERABLE
        if bb.kb is None or not bb.kb.is_built():
            log.warning("no knowledge base loaded — adherence checks will be "
                        "skipped; run `python -m qa_swarm.cli kb <docs>` first")
