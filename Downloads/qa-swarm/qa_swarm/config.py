"""Central configuration. Everything is overridable via environment variables
(or a .env file), which is exactly what you want for Cloud Run / Docker Swarm
where config comes from the environment, not code.
"""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="QA_", env_file=".env", extra="ignore"
    )

    # --- LLM provider ------------------------------------------------------ #
    # "mock"       -> no network, deterministic stub (run the whole pipeline offline)
    # "gemini"     -> Gemini Developer API (uses GEMINI_API_KEY / your student key)
    # "vertex"     -> Gemini via Vertex AI (uses your GCP project + ADC)
    # "openrouter" -> OpenRouter unified API (no quota limits, better models)
    llm_provider: str = "mock"

    # Defaults chosen for broad availability on student/free tiers.
    # Upgrade paths once you confirm access:
    #   chat:  gemini-2.5-flash -> gemini-3-flash -> gemini-3.5-flash
    #   embed: gemini-embedding-001 -> gemini-embedding-2
    #   openrouter chat: openrouter/anthropic/claude-3-5-sonnet
    #   openrouter embed: openrouter/jina/jina-embeddings-v3
    chat_model: str = "gemini-2.5-flash"
    embed_model: str = "gemini-embedding-001"

    # Gemini Developer API key (student access). The google-genai SDK also reads
    # GEMINI_API_KEY / GOOGLE_API_KEY directly; we surface it here for clarity.
    gemini_api_key: str = ""

    # OpenRouter API key and settings (https://openrouter.ai/keys)
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # Vertex AI settings (only used when llm_provider == "vertex")
    gcp_project: str = ""
    gcp_location: str = "us-central1"

    # --- Retrieval --------------------------------------------------------- #
    chunk_chars: int = 1200          # ~ a few paragraphs
    chunk_overlap: int = 150
    top_k: int = 4                   # chunks retrieved per requirement
    use_chroma: bool = True          # falls back to in-memory store if unavailable
    use_embeddings: bool = True      # set to false to skip embedding (for testing with mock)

    # --- Knowledge base (documentation lives here, persistent) ------------- #
    kb_dir: str = "kb_store"         # where the documentation index + reqs persist
    kb_collection: str = "documentation"

    # --- Batch / swarm ----------------------------------------------------- #
    # How many reports a single process QAs at once (the local "swarm" width).
    batch_concurrency: int = 4

    # --- Transport (logical now, real swarm later) ------------------------- #
    # "memory" -> in-process asyncio (single container, the MVP)
    # "redis"  -> distributed workers (Docker Swarm / GKE)
    transport: str = "memory"
    redis_url: str = "redis://localhost:6379/0"

    # --- Concurrency ------------------------------------------------------- #
    max_parallel_agents: int = 8     # cap on concurrent LLM calls

    # --- Output ------------------------------------------------------------ #
    output_dir: str = "out"


settings = Settings()
