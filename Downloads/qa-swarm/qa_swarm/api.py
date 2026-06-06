"""FastAPI front door for the swarm.

    uvicorn qa_swarm.api:app --reload --port 8080
    # or simply:  python main.py

The documentation knowledge base is loaded server-side at startup; clients only
ever send reports. A small single-page UI is served at "/".

Endpoints:
  GET  /health              liveness + KB status
  GET  /config              effective settings (for the Settings screen)
  GET  /requirements        the KB requirements registry, grouped by category
  POST /kb/build            upload documentation file(s) -> add to the KB
  POST /qa                  upload report(s) -> JSON QAReport(s); also persisted
  POST /qa/report.html      upload ONE report -> rendered HTML report
  GET  /runs                list previously QA'd reports (from the output dir)
  GET  /runs/{stem}         the full QAReport JSON for one past run
  GET  /runs/{stem}/html    the rendered HTML for one past run
  GET  /                    the web UI
"""
from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .knowledge_base import KnowledgeBase
from .orchestrator import run_batch, run_qa
from .reporting.report import render_html
from .schemas import QAReport

app = FastAPI(title="QA Agent Swarm", version="0.2.0")
KB = KnowledgeBase()  # shared documentation knowledge base

_WEB_DIR = Path(__file__).parent / "web"
_OUT_DIR = Path(settings.output_dir)


def _out_dir() -> Path:
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    return _OUT_DIR


def _persist(report: QAReport) -> str:
    """Write <stem>.json and <stem>.html into the output dir, return the stem."""
    stem = Path(report.report_name).stem or "report"
    out = _out_dir()
    (out / f"{stem}.json").write_text(report.model_dump_json(indent=2))
    render_html(report, str(out / f"{stem}.html"))
    return stem


# --------------------------------------------------------------------------- #
# Status / config
# --------------------------------------------------------------------------- #
@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "provider": settings.llm_provider,
            "chat_model": settings.chat_model,
            "kb_built": KB.is_built(), "kb_requirements": len(KB.requirements)}


@app.get("/config")
async def config() -> dict:
    return {
        "provider": settings.llm_provider,
        "chat_model": settings.chat_model,
        "embed_model": settings.embed_model,
        "kb_dir": settings.kb_dir,
        "use_chroma": settings.use_chroma,
        "top_k": settings.top_k,
        "batch_concurrency": settings.batch_concurrency,
        "max_parallel_agents": settings.max_parallel_agents,
        "transport": settings.transport,
        "output_dir": settings.output_dir,
    }


@app.get("/requirements")
async def requirements() -> dict:
    by_cat: dict[str, list[dict]] = {}
    for r in KB.requirements:
        by_cat.setdefault(r.category, []).append(r.model_dump())
    sources = sorted({r.source for r in KB.requirements if r.source})
    return {"total": len(KB.requirements), "sources": sources,
            "categories": by_cat}


@app.get("/kb/summary")
async def kb_summary() -> dict:
    return KB.summary()


@app.post("/kb/reset")
async def kb_reset() -> dict:
    KB.reset()
    return {"ok": True, "kb_requirements": len(KB.requirements)}


# --------------------------------------------------------------------------- #
# Uploads
# --------------------------------------------------------------------------- #
async def _save(files: list[UploadFile], tmp: str) -> list[str]:
    paths = []
    for f in files:
        dest = Path(tmp) / (f.filename or "upload.bin")
        dest.write_bytes(await f.read())
        paths.append(str(dest))
    return paths


@app.post("/kb/build")
async def kb_build(files: list[UploadFile] = File(...)) -> JSONResponse:
    with tempfile.TemporaryDirectory() as tmp:
        await KB.add_docs(await _save(files, tmp))
    return JSONResponse({"kb_requirements": len(KB.requirements),
                         "categories": sorted({r.category for r in KB.requirements})})


@app.post("/qa")
async def qa(files: list[UploadFile] = File(...)) -> JSONResponse:
    with tempfile.TemporaryDirectory() as tmp:
        reports = await run_batch(await _save(files, tmp), kb=KB)
    for r in reports:
        _persist(r)  # so the run shows up in history
    return JSONResponse([r.model_dump() for r in reports])


@app.post("/qa/report.html", response_class=HTMLResponse)
async def qa_html(files: list[UploadFile] = File(...)) -> HTMLResponse:
    with tempfile.TemporaryDirectory() as tmp:
        paths = await _save(files, tmp)
        report = await run_qa(paths, kb=KB)
        out = render_html(report, str(Path(tmp) / "report.html"))
        return HTMLResponse(Path(out).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# History (reads the persisted output dir)
# --------------------------------------------------------------------------- #
@app.get("/runs")
async def runs() -> list[dict]:
    out = _out_dir()
    items = []
    for jf in out.glob("*.json"):
        try:
            report = QAReport.model_validate_json(jf.read_text())
        except Exception:
            continue
        items.append({
            "stem": jf.stem,
            "report_name": report.report_name or jf.stem,
            "overall_score": report.overall_score,
            "n_issues": len(report.issues()),
            "dimension_scores": [d.model_dump() for d in report.dimension_scores],
            "modified": datetime.fromtimestamp(
                jf.stat().st_mtime, tz=timezone.utc).isoformat(),
        })
    items.sort(key=lambda x: x["modified"], reverse=True)
    return items


@app.get("/runs/{stem}")
async def run_detail(stem: str) -> JSONResponse:
    jf = _out_dir() / f"{Path(stem).stem}.json"
    if not jf.exists():
        raise HTTPException(status_code=404, detail="run not found")
    return JSONResponse(QAReport.model_validate_json(jf.read_text()).model_dump())


@app.get("/runs/{stem}/html", response_class=HTMLResponse)
async def run_html(stem: str) -> HTMLResponse:
    hf = _out_dir() / f"{Path(stem).stem}.html"
    if not hf.exists():
        raise HTTPException(status_code=404, detail="report html not found")
    return HTMLResponse(hf.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Summarization & Q&A
# --------------------------------------------------------------------------- #
@app.post("/qa/summarize")
async def summarize(request: Request) -> JSONResponse:
    body = await request.json()
    prompt = body.get("prompt", "")
    try:
        result = await KB.llm.chat_text(prompt, task="summarize")
        return JSONResponse({"summary": result})
    except Exception as e:
        return JSONResponse(
            {"summary": f"[Summary generation failed: {str(e)[:100]}. Please check LLM provider configuration.]"},
            status_code=200
        )


@app.post("/qa/ask")
async def ask_question(request: Request) -> JSONResponse:
    """Ask questions about the knowledge base and QA reports.

    Supports queries like:
    - "What are the approval requirements?"
    - "Summarize the main data quality issues"
    - "What compliance gaps were found across all reports?"
    """
    body = await request.json()
    question = body.get("question", "").strip()
    context_type = body.get("context", "kb")  # "kb" or report stem

    if not question:
        return JSONResponse({"error": "question required"}, status_code=400)

    try:
        # If context is a specific report, retrieve its data
        if context_type != "kb":
            try:
                report_path = _out_dir() / f"{Path(context_type).stem}.json"
                if report_path.exists():
                    report_json = report_path.read_text()
                    context_data = f"Report data:\n{report_json[:2000]}"  # Limit to avoid token overflow
                else:
                    context_data = ""
            except:
                context_data = ""
        else:
            # Use KB context: retrieve relevant requirements
            req_summary = KB.summary()
            context_data = f"Knowledge Base Summary:\n{req_summary['paragraph']}"

        prompt = f"""{context_data}

Question: {question}

Provide a concise, actionable answer based on the above information."""

        answer = await KB.llm.chat_text(prompt, task="ask_question")
        return JSONResponse({"answer": answer})

    except Exception as e:
        return JSONResponse(
            {"error": f"Question answering failed: {str(e)[:100]}"},
            status_code=500
        )


# --------------------------------------------------------------------------- #
# Web UI (mounted last so it doesn't shadow the API routes)
# --------------------------------------------------------------------------- #
@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    return HTMLResponse((_WEB_DIR / "index.html").read_text(encoding="utf-8"))


if _WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(_WEB_DIR)), name="static")
