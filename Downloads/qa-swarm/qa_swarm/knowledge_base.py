"""The documentation knowledge base.

This is the big shift from the two-upload design: the documentation (SOPs,
standards, regulatory guides) is ingested ONCE into a persistent store and
reused for every report. At QA time we only feed a report; adherence checks
retrieve the governing clauses from here, so every finding can cite its source.

Building the KB does two things:
  1. chunk + embed the docs into a persistent vector index (for clause retrieval)
  2. extract a checkable requirements registry (persisted as JSON), each tagged
     with the document it came from — that tag is what makes findings grounded.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from pathlib import Path

from .config import settings
from .ingestion.chunker import chunk_document
from .ingestion.index import VectorIndex
from .ingestion.loaders import load_document
from .llm import BaseLLM, get_llm
from .schemas import Requirement

log = logging.getLogger("qa_swarm.kb")


def _norm(text: str) -> str:
    """Normalise a requirement for duplicate detection."""
    return re.sub(r"\s+", " ", (text or "").strip().lower())

_EXTRACT = """You are turning a piece of documentation (an SOP / standard /
guide) into a QA checklist. Extract the concrete, checkable requirements that a
report must satisfy. Each should be a single testable expectation, not a vague
theme. Assign a category (approvals, data quality, documentation, process) and a
severity (critical | major | minor). Mark numeric=true if it encodes a checkable
threshold or tolerance (e.g. "within 10%", "rounded to nearest thousand").

Document name: {name}
Documentation:
\"\"\"{text}\"\"\"

Return JSON only:
{{"requirements": [
  {{"requirement_id": "R01", "text": "...", "category": "...",
    "severity": "critical|major|minor", "numeric": false}}
]}}"""


class KnowledgeBase:
    def __init__(self, llm: BaseLLM | None = None, kb_dir: str | None = None):
        self.llm = llm or get_llm()
        self.dir = Path(kb_dir or settings.kb_dir)
        self.index = VectorIndex(self.llm, name=settings.kb_collection,
                                 persist_dir=str(self.dir))
        self.requirements: list[Requirement] = []
        self._load_requirements()

    # ----------------------------------------------------------------- build #
    async def add_docs(self, paths: list[str]) -> None:
        """Ingest documentation files into the KB (additive)."""
        for path in paths:
            doc = chunk_document(load_document(path))
            source = Path(path).stem.replace("_", " ").title()
            for ch in doc.chunks:
                ch.source = source
            await self.index.add_chunks(doc.chunks)
            # Only extract requirements if this source is new
            if not any(r.source == source for r in self.requirements):
                await self._extract_requirements(doc.text, source)
                log.info("KB +%d chunks, %d reqs from %s",
                         len(doc.chunks), len(self.requirements), source)
            else:
                log.info("KB +%d chunks (reqs cached for %s)",
                         len(doc.chunks), source)
        self._save_requirements()

    async def _extract_requirements(self, text: str, source: str) -> None:
        out = await self.llm.chat_json(
            _EXTRACT.format(name=source, text=text[:12000]),
            task="extract_requirements",
        )
        seen = {_norm(r.text) for r in self.requirements}
        for r in out.get("requirements", []):
            body = (r.get("text") or "").strip()
            key = _norm(body)
            if not body or key in seen:   # skip blanks and near-duplicates
                continue
            seen.add(key)
            # Normalize severity to lowercase (LLM may return mixed case)
            severity = (r.get("severity") or "major").lower()
            if severity not in ("critical", "major", "minor", "info"):
                severity = "major"
            self.requirements.append(Requirement(
                requirement_id=f"R{len(self.requirements) + 1:03d}",
                text=body,
                category=r.get("category", "general"),
                severity=severity,
                numeric=bool(r.get("numeric", False)),
                source=source,
            ))

    def reset(self) -> None:
        """Wipe the KB completely — requirements + vector index on disk — and
        start a fresh empty index. Use this to rebuild from a single source."""
        self.requirements = []
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.index = VectorIndex(self.llm, name=settings.kb_collection,
                                 persist_dir=str(self.dir))
        log.info("KB reset — store cleared at %s", self.dir)

    def summary(self) -> dict:
        """A human-readable paragraph + stats describing what the KB covers."""
        reqs = self.requirements
        sources = sorted({r.source for r in reqs if r.source})
        by_cat: dict[str, int] = {}
        for r in reqs:
            by_cat[r.category] = by_cat.get(r.category, 0) + 1
        ordered = sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)

        if not reqs:
            para = ("The knowledge base is empty. Add a guideline / SOP document "
                    "to extract the requirements every report will be checked against.")
        else:
            src_txt = ", ".join(sources) if sources else "the ingested documentation"
            cat_txt = ", ".join(f"{c} ({n})" for c, n in ordered)
            top_cat, top_n = ordered[0]
            n_numeric = sum(1 for r in reqs if r.numeric)
            para = (
                f"This knowledge base holds {len(reqs)} checkable requirement"
                f"{'s' if len(reqs) != 1 else ''} extracted from {src_txt}. "
                f"Coverage spans {len(ordered)} categor"
                f"{'ies' if len(ordered) != 1 else 'y'} — {cat_txt} — with the "
                f"largest focus on {top_cat} ({top_n} requirement"
                f"{'s' if top_n != 1 else ''}). "
                f"{n_numeric} of them encode a numeric threshold or tolerance that "
                f"is checked deterministically. Every report you QA is validated "
                f"against each requirement, and each finding cites the governing "
                f"clause it came from."
            )
        return {"paragraph": para, "total": len(reqs), "sources": sources,
                "categories": ordered}

    # --------------------------------------------------------------- retrieve #
    async def grounding(self, query: str, k: int = 1):
        """Top documentation chunk(s) for a query — used to cite the clause."""
        return await self.index.search(query, k=k)

    # ------------------------------------------------------------ persistence #
    @property
    def _req_path(self) -> Path:
        return self.dir / "requirements.json"

    def _save_requirements(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self._req_path.write_text(json.dumps(
            [r.model_dump() for r in self.requirements], indent=2))

    def _load_requirements(self) -> None:
        if self._req_path.exists():
            self.requirements = [Requirement(**r)
                                 for r in json.loads(self._req_path.read_text())]

    def is_built(self) -> bool:
        return bool(self.requirements)
