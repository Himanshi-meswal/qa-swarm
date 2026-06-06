"""Ingestion agents.

One logical worker per document: chunk it and build its vector index. These run
concurrently — this is the fan-out tier that would become N replicated
containers in a true swarm.
"""
from __future__ import annotations

from .base import Agent, Blackboard, gather_bounded
from ..ingestion.chunker import chunk_document
from ..ingestion.index import VectorIndex


class IngestionAgent(Agent):
    name = "ingestion"

    async def run(self, bb: Blackboard) -> None:
        await gather_bounded(self._ingest(bb, d) for d in bb.documents)

    async def _ingest(self, bb: Blackboard, doc) -> None:
        chunk_document(doc)
        index = VectorIndex(bb.llm, name=f"doc-{doc.doc_id}")
        await index.add_chunks(doc.chunks)
        bb.indexes[doc.doc_id] = index
