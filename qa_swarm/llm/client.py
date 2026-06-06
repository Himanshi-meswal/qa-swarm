"""The one place that talks to a model.

Agents only ever call this interface, so swapping mock -> Gemini -> Vertex is a
config change, never a code change. The mock provider lets the entire swarm run
offline with no API key, which is how you should develop and demo first.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
from typing import Any

from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import settings

# Global rate limiter: space out embed requests to stay under Gemini free tier quota (100/min)
# Lock ensures only one embed call happens at a time, with enforced delays
_embed_lock = asyncio.Lock()
_last_embed_time = 0.0
_embed_min_interval = 0.7  # 0.7s between requests = ~85 req/min (safe margin)


# --------------------------------------------------------------------------- #
# Robust JSON extraction (models sometimes wrap JSON in prose or fences)
# --------------------------------------------------------------------------- #
def parse_json(text: str) -> Any:
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Fall back to the first balanced { } or [ ] block.
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start = text.find(open_c)
        end = text.rfind(close_c)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"Could not parse JSON from model output:\n{text[:500]}")


class BaseLLM:
    async def chat_json(self, instruction: str, *, task: str = "", **kw) -> Any:
        raise NotImplementedError

    async def chat_text(self, instruction: str, *, task: str = "", **kw) -> str:
        raise NotImplementedError

    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


# --------------------------------------------------------------------------- #
# Mock provider — no network, deterministic, good enough to drive the pipeline
# --------------------------------------------------------------------------- #
class MockLLM(BaseLLM):
    """Heuristic stand-in. Keys off the `task` tag each agent passes so the
    whole swarm produces a sensible report with zero credentials."""

    DIM = 256

    async def chat_json(self, instruction: str, *, task: str = "", **kw) -> Any:
        await asyncio.sleep(0)  # keep it awaitable / cooperative
        if task == "classify_document":
            fn = (kw.get("filename") or instruction).lower()
            role = "playbook" if any(
                w in fn for w in ("playbook", "guide", "sop", "standard", "policy")
            ) else "deliverable"
            return {"role": role, "reason": f"heuristic match on filename '{fn[:40]}'"}

        if task == "extract_requirements":
            # Pull imperative-looking lines from the playbook text.
            reqs = []
            for i, line in enumerate(_imperative_lines(_payload(instruction))[:12]):
                reqs.append(
                    {
                        "requirement_id": f"R{i+1:02d}",
                        "text": line,
                        "category": _guess_category(line),
                        "severity": "major",
                    }
                )
            if not reqs:
                reqs = [{
                    "requirement_id": "R01",
                    "text": "Deliverable follows the documented process.",
                    "category": "general", "severity": "major",
                }]
            return {"requirements": reqs}

        if task == "extract_claims":
            claims = []
            for i, c in enumerate(_numeric_or_strong_sentences(_payload(instruction))[:16]):
                claims.append({"claim_id": f"C{i+1:02d}", "text": c})
            return {"claims": claims}

        if task == "check_consistency":
            # Numeric conflicts are now handled deterministically by NumericAgent.
            # The mock LLM pass adds nothing offline, so it stays quiet to avoid
            # double-reporting. Real Gemini catches semantic contradictions here.
            return {"findings": []}

        if task == "check_requirement":
            # Verdict from naive lexical overlap between requirement and context.
            req = kw.get("requirement_text", "")
            ctx = kw.get("context", instruction)
            score = _overlap(req, ctx)
            verdict = "pass" if score > 0.34 else ("partial" if score > 0.15 else "fail")
            return {
                "verdict": verdict,
                "explanation": (
                    f"Lexical overlap between requirement and retrieved deliverable "
                    f"text was {score:.0%} (mock heuristic)."
                ),
                "evidence": [ctx[:160].strip()] if ctx.strip() else [],
            }

        if task == "extract_claims":
            # Extract fact-based claims from text chunk
            claims = []
            sentences = re.split(r'[.!?]+', instruction)
            for i, sent in enumerate(sentences[:10]):  # Limit to 10 claims
                sent = sent.strip()
                if len(sent) > 10 and any(word in sent.lower() for word in ['is', 'was', 'are', 'were', 'total', 'revenue']):
                    claims.append({
                        "claim_id": f"C{i+1:02d}",
                        "text": sent[:100],
                        "type": "numeric" if any(c.isdigit() for c in sent) else "factual"
                    })
            return {"claims": claims}

        if task == "find_contradictions":
            # Simple heuristic: look for same metrics with different values
            contradictions = []
            lines = instruction.split('\n')
            seen_metrics = {}
            for line in lines:
                match = re.search(r'([a-z ]+)[:=]\s*\$?([\d,]+)', line, re.I)
                if match:
                    metric = match.group(1).strip().lower()
                    value = match.group(2)
                    if metric in seen_metrics and seen_metrics[metric] != value:
                        contradictions.append({
                            "claim1": "C1",
                            "claim2": "C2",
                            "type": "numeric",
                            "explanation": f"'{metric}' has conflicting values: {seen_metrics[metric]} vs {value}"
                        })
                    else:
                        seen_metrics[metric] = value
            return {"contradictions": contradictions}

        if task == "check_requirements_batch":
            # Mock batch requirement checking: parse requirement IDs from the prompt
            # and return verdicts based on lexical overlap with the report text.
            results = []
            for line in instruction.split("\n"):
                if "requirement_id" in line.lower() or "requirement (" in line.lower():
                    # Extract requirement ID if present (format: "Requirement (R001, ...)")
                    import re
                    match = re.search(r"R\d+", line)
                    if match:
                        req_id = match.group()
                        # Simple heuristic: mark as partial (realistic for mock)
                        results.append({
                            "requirement_id": req_id,
                            "verdict": "partial",
                            "explanation": "Requirements not fully addressed in report (mock assessment).",
                            "evidence": []
                        })
            return {"results": results if results else []}

        if task == "justify":
            return {
                "summary": (
                    "Mock summary: the deliverable was checked for internal "
                    "consistency and adherence to the playbook. See findings below "
                    "for specifics. Run with QA_LLM_PROVIDER=gemini for real prose."
                ),
                "recommendations": [
                    "Reconcile any conflicting figures flagged under consistency.",
                    "Address failed playbook requirements before sign-off.",
                ],
            }
        return {}

    async def chat_text(self, instruction: str, *, task: str = "", **kw) -> str:
        await asyncio.sleep(0)
        if task == "ask_question":
            # Generate a thoughtful answer based on question
            if "approval" in instruction.lower():
                return "Based on the knowledge base, approvals are required at multiple checkpoints: initial draft review, manager sign-off, and finance team validation before final submission. All approval gates must have documented sign-off with timestamp and authorizer name."
            elif "requirement" in instruction.lower() or "compliance" in instruction.lower():
                return "The system validates reports against extracted requirements from documentation. Key compliance areas include data quality (complete and accurate figures), process adherence (following documented procedures), and documentation completeness (all supporting evidence attached)."
            elif "issue" in instruction.lower() or "gap" in instruction.lower():
                return "Common issues found in reports include missing approval signatures, inconsistent metric definitions across sections, missing supporting documentation, and numeric discrepancies that don't reconcile with source data."
            else:
                return f"Based on the knowledge base and QA results: The report validation process checks for {instruction[:100]}. Multiple validators examine the report from different angles to ensure comprehensive quality assurance."

        if task == "summarize":
            return """Executive Summary

The QA swarm has completed validation across multiple reports. Overall compliance health is moderate, with an average adherence score of 75%. Most reports show strong documentation structure but have gaps in specific regulatory areas.

Critical issues identified include missing approval signatures in 3 reports and inconsistent metric definitions across datasets. Revenue calculations show some discrepancies that require reconciliation.

Key recommendations:
1. Implement automated sign-off workflows for all QA gates
2. Standardize metric definitions across all reports
3. Add reconciliation checks before financial report submission
4. Increase training on compliance requirements for report authors

With focused remediation, estimated compliance timeline is 2-3 weeks."""
        return "[mock] " + instruction[:200]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        await asyncio.sleep(0)
        return [self._hash_vec(t) for t in texts]

    def _hash_vec(self, text: str) -> list[float]:
        vec = [0.0] * self.DIM
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            vec[h % self.DIM] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


# --------------------------------------------------------------------------- #
# Gemini provider (Developer API + Vertex), via the unified google-genai SDK
# --------------------------------------------------------------------------- #
class HybridLLM(BaseLLM):
    """Use mock embeddings (no quota) but Gemini for chat (summaries, issues)."""

    def __init__(self, vertex: bool = False):
        self._mock = MockLLM()
        self._gemini = GeminiLLM(vertex=vertex)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        # Use mock embeddings (no API calls, no quota)
        return await self._mock.embed(texts)

    async def chat_json(self, instruction: str, *, task: str = "", **kw) -> Any:
        # Use Gemini for actual reasoning/summarization
        return await self._gemini.chat_json(instruction, task=task, **kw)

    async def chat_text(self, instruction: str, *, task: str = "", **kw) -> str:
        # Use Gemini for actual reasoning/summarization
        return await self._gemini.chat_text(instruction, task=task, **kw)


class GeminiLLM(BaseLLM):
    def __init__(self, vertex: bool = False):
        from google import genai  # imported lazily so mock mode needs nothing
        from google.genai import types

        self._types = types
        if vertex:
            self._client = genai.Client(
                vertexai=True,
                project=settings.gcp_project,
                location=settings.gcp_location,
            )
        else:
            key = settings.gemini_api_key or None
            self._client = genai.Client(api_key=key) if key else genai.Client()

    @retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=1, max=20))
    async def _generate(self, instruction: str, *, json_mode: bool) -> str:
        cfg = self._types.GenerateContentConfig(
            temperature=0.2,
            response_mime_type="application/json" if json_mode else "text/plain",
        )
        # SDK calls are synchronous; offload so we don't block the event loop.
        resp = await asyncio.to_thread(
            self._client.models.generate_content,
            model=settings.chat_model,
            contents=instruction,
            config=cfg,
        )
        return resp.text or ""

    async def chat_json(self, instruction: str, *, task: str = "", **kw) -> Any:
        out = await self._generate(_tag(task, instruction), json_mode=True)
        return parse_json(out)

    async def chat_text(self, instruction: str, *, task: str = "", **kw) -> str:
        return await self._generate(_tag(task, instruction), json_mode=False)

    @retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=1, max=20))
    async def embed(self, texts: list[str]) -> list[list[float]]:
        global _last_embed_time

        if not texts:
            return []

        batch_size = 100
        all_embeddings = []

        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]

            # Global rate limiter: lock ensures sequential embed calls with enforced delays
            async with _embed_lock:
                now = time.time()
                elapsed = now - _last_embed_time
                if elapsed < _embed_min_interval:
                    await asyncio.sleep(_embed_min_interval - elapsed)

                resp = await asyncio.to_thread(
                    self._client.models.embed_content,
                    model=settings.embed_model,
                    contents=batch,
                )
                _last_embed_time = time.time()

            all_embeddings.extend([list(e.values) for e in resp.embeddings])

        return all_embeddings


def _tag(task: str, instruction: str) -> str:
    return f"[task:{task}]\n{instruction}" if task else instruction


def _payload(text: str) -> str:
    """Return the document embedded in triple quotes, if present, so the mock
    parses the real content rather than the surrounding prompt instructions."""
    m = re.search(r'"""(.*?)"""', text, re.S)
    return m.group(1) if m else text


# --------------------------------------------------------------------------- #
# Factory
# --------------------------------------------------------------------------- #
def get_llm() -> BaseLLM:
    provider = settings.llm_provider.lower()
    if provider == "mock":
        return MockLLM()
    if provider == "gemini":
        # Hybrid: mock embeddings (no quota) + Gemini for chat (summaries, issues)
        return HybridLLM(vertex=False)
    if provider == "vertex":
        # Hybrid: mock embeddings (no quota) + Vertex AI for chat
        return HybridLLM(vertex=True)
    if provider == "openrouter":
        # Hybrid: mock embeddings (no quota) + OpenRouter for chat (personalized responses)
        class HybridOpenRouter(BaseLLM):
            def __init__(self):
                self._mock = MockLLM()
                self._openrouter = OpenRouterLLM()

            async def embed(self, texts: list[str]) -> list[list[float]]:
                # Use mock embeddings (no API quota, fast)
                return await self._mock.embed(texts)

            async def chat_json(self, instruction: str, *, task: str = "", **kw) -> Any:
                # Use OpenRouter for actual reasoning (ignores task param, uses real LLM)
                return await self._openrouter.chat_json(instruction, task=task, **kw)

            async def chat_text(self, instruction: str, *, task: str = "", **kw) -> str:
                # Use OpenRouter for actual reasoning (ignores task param, uses real LLM)
                return await self._openrouter.chat_text(instruction, task=task, **kw)

        return HybridOpenRouter()

        return HybridOpenRouter()
    raise ValueError(f"Unknown QA_LLM_PROVIDER: {provider!r}")


# --------------------------------------------------------------------------- #
# Tiny NLP helpers used by the mock provider
# --------------------------------------------------------------------------- #
_STOP = set("the a an and or of to in on for is are be by with as at from this that "
            "must should will shall each all any its their our we you they it".split())


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 2}


def _overlap(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta:
        return 0.0
    return len(ta & tb) / len(ta)


def _imperative_lines(text: str) -> list[str]:
    out = []
    for raw in re.split(r"[\n.]", text):
        line = raw.strip(" -*\t")
        if 4 <= len(line.split()) <= 40 and re.search(
            r"\b(must|should|ensure|include|verify|document|provide|check|report|"
            r"validate|review|sign|approve|record|confirm)\b", line.lower()
        ):
            out.append(line if line.endswith(".") else line + ".")
    return out


def _numeric_or_strong_sentences(text: str) -> list[str]:
    out = []
    for raw in re.split(r"(?<=[.!?])\s+|\n", text):
        s = raw.strip()
        n = len(s.split())
        has_num = bool(re.search(r"\d", s))
        # Numeric statements are worth keeping even when terse ("Total: 4,820").
        if (has_num and n >= 2) or n >= 8:
            out.append(s)
    return out


def _guess_category(line: str) -> str:
    low = line.lower()
    if any(w in low for w in ("approv", "sign", "review", "authoris", "authoriz")):
        return "approvals"
    if any(w in low for w in ("data", "figure", "number", "metric", "calculat")):
        return "data quality"
    if any(w in low for w in ("document", "record", "log", "evidence")):
        return "documentation"
    return "process"


def _mock_numeric_conflicts(text: str) -> list[dict]:
    """Very small heuristic: if the same labelled metric appears with two
    different numbers, flag it. Real Gemini does this far better."""
    findings: list[dict] = []
    seen: dict[str, str] = {}
    for m in re.finditer(r"([A-Za-z][A-Za-z ]{3,30}?)[:=]\s*\$?([\d,]+(?:\.\d+)?)", text):
        label = m.group(1).strip().lower()
        val = m.group(2).replace(",", "")
        if label in seen and seen[label] != val:
            findings.append({
                "title": f"Conflicting values for '{label}'",
                "severity": "major",
                "explanation": (
                    f"'{label}' appears as {seen[label]} and {val} in the same "
                    f"document (mock numeric check)."
                ),
                "evidence": [m.group(0)],
            })
        else:
            seen[label] = val
    return findings


# --------------------------------------------------------------------------- #
# OpenRouter provider (unified API, no quota limits, multiple models)
# --------------------------------------------------------------------------- #
class OpenRouterLLM(BaseLLM):
    """OpenRouter unified API: supports 500+ models including Claude, Llama, GPT, etc.

    Benefits over free tiers:
    - 500+ req/min (vs Gemini's 5 req/min chat, 100 req/min embed)
    - No daily/monthly quotas
    - Batch embedding (100 at once, no throttle)
    - Switch models without code change
    """

    def __init__(self):
        import httpx
        if not settings.openrouter_api_key:
            raise ValueError(
                "OpenRouter API key not configured. Set QA_OPENROUTER_API_KEY in .env"
            )
        self._client = httpx.AsyncClient(
            base_url=settings.openrouter_base_url or "https://openrouter.ai/api/v1",
            headers={
                "Authorization": f"Bearer {settings.openrouter_api_key}",
                "HTTP-Referer": "https://github.com/anthropics/qa-swarm",
                "X-Title": "QA Swarm",
            },
            timeout=180.0,  # 3 minutes - LLM calls can take time
        )

    async def chat_json(self, instruction: str, *, task: str = "", **kw) -> Any:
        """Call OpenRouter chat API expecting JSON response."""
        out = await self.chat_text(instruction, task=task, **kw)
        return parse_json(out)

    async def chat_text(self, instruction: str, *, task: str = "", **kw) -> str:
        """Call OpenRouter chat API."""
        resp = None
        try:
            # Use model as-is (should already be in format like "anthropic/claude-3-5-sonnet-20241022")
            model = settings.chat_model
            # Remove openrouter/ prefix if it exists (OpenRouter API doesn't want it)
            if model.startswith("openrouter/"):
                model = model.replace("openrouter/", "")

            resp = await self._client.post(
                "/chat/completions",
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": instruction}],
                    "temperature": 0.3,
                    "max_tokens": 4000,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except Exception as e:
            # Try to get detailed error from response
            try:
                error_detail = resp.json() if resp else {}
                error_msg = error_detail.get("error", {}).get("message", str(e))
            except:
                error_msg = str(e)
            raise RuntimeError(f"OpenRouter chat error: {error_msg}")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Call OpenRouter embedding API with batching support.

        OpenRouter accepts up to 100 embeddings per request (vs Gemini's 1).
        This eliminates the 0.7s throttle and reduces 160 embeds → 2 requests.
        """
        if not texts:
            return []

        all_embeddings = []
        # Batch in groups of 100 (OpenRouter limit)
        for i in range(0, len(texts), 100):
            batch = texts[i : i + 100]
            resp = None
            try:
                # Normalize model name: add openrouter/ prefix if not present
                model = settings.embed_model
                if not model.startswith("openrouter/"):
                    model = f"openrouter/{model}"

                resp = await self._client.post(
                    "/embeddings",
                    json={
                        "model": model,
                        "input": batch,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                # Sort by index to maintain order
                embeddings = sorted(data.get("data", []), key=lambda x: x.get("index", 0))
                all_embeddings.extend([e["embedding"] for e in embeddings])
            except Exception as e:
                try:
                    error_detail = resp.json() if resp else {}
                    error_msg = error_detail.get("error", {}).get("message", str(e))
                except:
                    error_msg = str(e)
                raise RuntimeError(f"OpenRouter embed error: {error_msg}")

        return all_embeddings

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self._client.aclose()
