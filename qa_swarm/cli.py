"""Command-line entry point.

Build the documentation knowledge base once:
    python -m qa_swarm.cli kb docs/revenue_sop.md docs/data_policy.pdf

Then QA a report (or a batch of them — the local swarm):
    python -m qa_swarm.cli qa reports/may2026.pdf
    python -m qa_swarm.cli qa reports/*.pdf --out out

Writes <stem>.json and <stem>.html per report into the output directory.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

from .config import settings
from .knowledge_base import KnowledgeBase
from .orchestrator import run_batch
from .reporting.report import render_html
from .schemas import QAReport


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s")


def _cmd_kb(args) -> None:
    kb = KnowledgeBase()
    asyncio.run(kb.add_docs(args.paths))
    print(f"\nKnowledge base updated at: {settings.kb_dir}")
    print(f"  documents ingested : {len(args.paths)}")
    print(f"  requirements now   : {len(kb.requirements)}")
    cats = sorted({r.category for r in kb.requirements})
    print(f"  categories         : {', '.join(cats)}")


def _write(report: QAReport, out: Path) -> str:
    stem = Path(report.report_name).stem or "report"
    (out / f"{stem}.json").write_text(report.model_dump_json(indent=2))
    return render_html(report, str(out / f"{stem}.html"))


def _cmd_qa(args) -> None:
    kb = KnowledgeBase()
    if not kb.is_built():
        print("WARNING: no knowledge base found — adherence checks will be "
              "skipped. Build one first with `qa_swarm.cli kb <docs>`.\n")
    reports = asyncio.run(run_batch(args.paths, kb=kb))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print(f"\nQA'd {len(reports)} report(s) against {len(kb.requirements)} "
          f"requirement(s):\n")
    for r in sorted(reports, key=lambda r: r.overall_score):
        path = _write(r, out)
        flags = []
        for d in r.dimension_scores:
            flags.append(f"{d.name[:4]}={d.score:.0f}")
        print(f"  {r.overall_score:5.1f}/100  {r.report_name:28s} "
              f"[{', '.join(flags)}]  {len(r.issues())} issue(s) -> {path}")


def main() -> None:
    ap = argparse.ArgumentParser(description="QA agent swarm.")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_kb = sub.add_parser("kb", help="build/update the documentation knowledge base")
    p_kb.add_argument("paths", nargs="+", help="documentation files (PDF/DOCX/MD/TXT)")
    p_kb.set_defaults(func=_cmd_kb)

    p_qa = sub.add_parser("qa", help="QA one or more reports")
    p_qa.add_argument("paths", nargs="+", help="report files (PDF/DOCX/MD/TXT)")
    p_qa.add_argument("--out", default=settings.output_dir)
    p_qa.set_defaults(func=_cmd_qa)

    args = ap.parse_args()
    _setup_logging(args.verbose)
    args.func(args)


if __name__ == "__main__":
    main()
