# QA Agent Swarm

A multi-agent system that reviews a **report** against a body of **documentation**
(SOPs, standards, regulatory guides), and produces a natural-language
justification plus visual charts.

The documentation is ingested **once** into a persistent RAG knowledge base. At
QA time you feed only a report. The system checks it on two axes:

- **Consistency** — does the report contradict itself? Conflicting numbers,
  totals that don't add up, disagreeing dates. The arithmetic checks are
  **deterministic** (decided by code, not the LLM).
- **Adherence** — did it follow the documentation? Each requirement is checked
  with RAG and every finding **cites the governing clause**.

It runs as a logical multi-agent swarm in one process, and scales to a **true
Docker Swarm** where a batch of reports fans out across replicated workers.

---

## How it works

```
                          ┌─────────────────────────────┐
                          │  Documentation knowledge base│  (built once, shared)
                          │  persistent RAG + requirements│
                          └──────────────┬──────────────┘
                                         │ grounding (cite clause)
Report in ─► Planner ─► Ingest report ─► ├─► Numeric validator   (rules) ─┐
                        chunk·embed·index├─► Consistency validator (LLM)  ─┼─► Aggregator ─► Reporter ─► output
                                         └─► Adherence validator  (KB RAG)─┘   score+NL      charts+HTML
```

Two levels of fan-out: inside one report, the validators run concurrently; across
many reports, each report is a job processed by a worker — that's the swarm.

| Agent | Role | Decided by | File |
|-------|------|-----------|------|
| Planner | Mark inputs as reports; confirm KB loaded | — | `agents/planner.py` |
| Ingestion | Chunk + embed + index the report | — | `agents/ingestion.py` |
| Numeric | Total-vs-sum / conflicting-value reconciliation | **rules** | `agents/numeric.py` |
| Consistency | Extract claims → detect semantic contradictions | LLM | `agents/consistency.py` |
| Adherence | Per-requirement RAG check, grounded in the KB | LLM + retrieval | `agents/adherence.py` |
| Aggregator | Severity-weighted scoring + justification | rules + LLM | `agents/aggregator.py` |
| Reporter | Charts + self-contained HTML | — | `reporting/` |

The knowledge base (`knowledge_base.py`) holds the persistent documentation index
plus a requirements registry, each requirement tagged with its source document —
that tag is what makes adherence findings grounded.

---

## Step by step (Mac + Windsurf)

### 1. Install
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Build the knowledge base once (offline, no key)
```bash
QA_LLM_PROVIDER=mock python -m qa_swarm.cli kb sample/docs/*.md
```
This persists the documentation index + requirements registry under `kb_store/`.

### 3. QA a report — and a batch (still offline)
```bash
# single
QA_LLM_PROVIDER=mock python -m qa_swarm.cli qa sample/reports/report_may2026.md
# batch (fans across batch_concurrency workers in-process)
QA_LLM_PROVIDER=mock python -m qa_swarm.cli qa sample/reports/*.md
open out/report_may2026.html
```
The May report shows a rule-decided revenue conflict (4,820,000 vs 4,640,000) and
missing process steps; the June report is clean (100/100).

### 4. Wire your Gemini student key
Copy `.env.example` to `.env`:
```bash
QA_LLM_PROVIDER=gemini
GEMINI_API_KEY=your_student_key
QA_CHAT_MODEL=gemini-2.5-flash       # or gemini-3-flash / gemini-3.5-flash
QA_EMBED_MODEL=gemini-embedding-001  # or gemini-embedding-2
```
Rebuild the KB (so the requirements come from Gemini, not the mock), then QA real
PDFs/DOCX:
```bash
rm -rf kb_store
python -m qa_swarm.cli kb /Users/himanshimeswal/Downloads/qa-swarm/sample/docs/revenue_reporting_guidelines.pdf
python -m qa_swarm.cli qa /path/to/report.pdf
```

### 5. Run the API
```bash
uvicorn qa_swarm.api:app --reload --port 8080
curl -F files=@sample/docs/revenue_reporting_sop.md http://localhost:8080/kb/build
curl -F files=@sample/reports/report_may2026.md http://localhost:8080/qa | python -m json.tool
```

### 6. Measure it (the part that makes it defensible)
```bash
QA_LLM_PROVIDER=mock python -m eval.evaluate
```
Reports precision / recall / F1 against `eval/gold.json`. Add more labelled
reports there to make the number meaningful; recall is most informative on the
real provider.

---

## Batch → true Docker Swarm

A batch of 5 reports = 5 jobs on the queue. Each worker replica pulls one,
runs the full agent swarm on it, and the Redis consumer group guarantees each
report is processed once. Scale throughput by adding replicas — no code change.

Local (Compose):
```bash
docker compose -f docker/docker-compose.yml --profile distributed up --scale worker=5
QA_TRANSPORT=redis python -m qa_swarm.enqueue sample/reports/*.md
```

Real swarm:
```bash
docker swarm init
docker build -t qa-swarm:latest -f docker/Dockerfile .
docker stack deploy -c docker/swarm-stack.yml qa
docker service scale qa_worker=8       # scale live
```

Replica count is a capacity dial you set: 5 reports through 3 replicas means 3
run immediately and 2 wait — correct, graceful behaviour, not a failure.

---

## Deploy to GCP (Cloud Run)

```bash
gcloud builds submit --tag gcr.io/PROJECT/qa-swarm -f docker/Dockerfile .
gcloud run deploy qa-swarm --image gcr.io/PROJECT/qa-swarm --region asia-south1 \
  --set-env-vars QA_LLM_PROVIDER=gemini \
  --set-secrets GEMINI_API_KEY=gemini-key:latest --allow-unauthenticated
```

Cloud Run instances are ephemeral, so the KB on local disk won't survive. Pick one:
- **Bake it in** — build the KB and copy `kb_store/` into the image (simplest).
- **GCS** — persist `kb_store/` to a bucket and sync on startup.
- **Managed vector DB** — Vertex AI Vector Search or hosted Chroma for scale.

For Vertex instead of the API key: set `QA_LLM_PROVIDER=vertex`, `QA_GCP_PROJECT`,
`QA_GCP_LOCATION`, and grant the service account *Vertex AI User*.

---

## Configuration (env vars, `QA_` prefix — see `config.py`)

| Var | Default | Notes |
|-----|---------|-------|
| `QA_LLM_PROVIDER` | `mock` | `mock` / `gemini` / `vertex` |
| `QA_CHAT_MODEL` | `gemini-2.5-flash` | |
| `QA_EMBED_MODEL` | `gemini-embedding-001` | |
| `QA_KB_DIR` | `kb_store` | persistent documentation KB |
| `QA_USE_CHROMA` | `true` | falls back to JSON-backed store offline |
| `QA_TRANSPORT` | `memory` | `memory` / `redis` |
| `QA_BATCH_CONCURRENCY` | `4` | reports QA'd at once per process |
| `QA_MAX_PARALLEL_AGENTS` | `8` | caps concurrent LLM calls |

---

## Honest framing for interviews

- The multi-agent split is the **intelligence**; the Docker Swarm is the
  **throughput** across many reports. One report doesn't need a cluster.
- Arithmetic is **rule-decided**, not LLM-decided — models are unreliable at it.
- Every adherence finding **cites its source clause**; no ungrounded verdicts.
- There's an **eval set** with precision/recall — extend it before you present.
