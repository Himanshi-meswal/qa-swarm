"""Vector index used for RAG.

Two lifetimes:
  * ephemeral  — built per report at QA time (consistency retrieval)
  * persistent — the documentation knowledge base, built once and reused

Tries ChromaDB (PersistentClient when a directory is given); if Chroma is
unavailable it falls back to a pure-Python cosine store that can still persist
to a JSON file, so the KB works even fully offline. Embeddings come from
whatever get_llm() returns (mock vectors offline, Gemini embeddings online).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from ..config import settings
from ..llm import BaseLLM
from ..schemas import Chunk


class _MemoryStore:
    """Pure-Python cosine store. Optionally persists to a JSON file."""

    def __init__(self, persist_path: str | None = None):
        self._vecs: list[list[float]] = []
        self._chunks: list[Chunk] = []
        self._persist_path = persist_path
        if persist_path and Path(persist_path).exists():
            self._load()

    def _load(self):
        data = json.loads(Path(self._persist_path).read_text())
        self._vecs = data["vecs"]
        self._chunks = [Chunk(**c) for c in data["chunks"]]

    def _save(self):
        if not self._persist_path:
            return
        Path(self._persist_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self._persist_path).write_text(json.dumps(
            {"vecs": self._vecs, "chunks": [c.model_dump() for c in self._chunks]}
        ))

    def add(self, chunks: list[Chunk], vecs: list[list[float]]):
        self._chunks.extend(chunks)
        self._vecs.extend(vecs)
        self._save()

    @staticmethod
    def _cos(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a)) or 1.0
        nb = math.sqrt(sum(y * y for y in b)) or 1.0
        return dot / (na * nb)

    def query(self, qvec: list[float], k: int) -> list[Chunk]:
        scored = sorted(range(len(self._vecs)),
                        key=lambda i: self._cos(qvec, self._vecs[i]), reverse=True)
        return [self._chunks[i] for i in scored[:k]]

    def count(self) -> int:
        return len(self._chunks)


class _ChromaStore:
    def __init__(self, name: str, persist_dir: str | None = None):
        import chromadb

        self._client = (chromadb.PersistentClient(path=persist_dir)
                        if persist_dir else chromadb.EphemeralClient())
        self._col = self._client.get_or_create_collection(
            name=name, metadata={"hnsw:space": "cosine"})
        self._by_id: dict[str, Chunk] = {}

    def add(self, chunks: list[Chunk], vecs: list[list[float]]):
        self._col.add(
            ids=[c.chunk_id for c in chunks],
            embeddings=vecs,
            documents=[c.text for c in chunks],
            metadatas=[{"page": c.page or 0, "doc_id": c.doc_id,
                        "source": c.source or ""} for c in chunks],
        )
        for c in chunks:
            self._by_id[c.chunk_id] = c

    def query(self, qvec: list[float], k: int) -> list[Chunk]:
        res = self._col.query(query_embeddings=[qvec], n_results=k)
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        out = []
        for i, cid in enumerate(ids):
            if cid in self._by_id:                       # same-process cache
                out.append(self._by_id[cid])
            else:                                        # reopened persistent store
                m = metas[i] if i < len(metas) else {}
                out.append(Chunk(chunk_id=cid, doc_id=m.get("doc_id", ""),
                                 text=docs[i] if i < len(docs) else "",
                                 page=(m.get("page") or None),
                                 source=m.get("source", "")))
        return out

    def count(self) -> int:
        return self._col.count()


class VectorIndex:
    """Embeds chunks once, then answers nearest-neighbour text queries."""

    def __init__(self, llm: BaseLLM, name: str = "qa",
                 persist_dir: str | None = None):
        self._llm = llm
        self._store = self._make_store(name, persist_dir)

    @staticmethod
    def _make_store(name: str, persist_dir: str | None):
        if settings.use_chroma:
            try:
                return _ChromaStore(name, persist_dir)
            except Exception:
                pass  # fall through to memory
        json_path = (str(Path(persist_dir) / f"{name}.json")
                     if persist_dir else None)
        return _MemoryStore(json_path)

    async def add_chunks(self, chunks: list[Chunk]):
        if not chunks:
            return
        vecs = await self._llm.embed([c.text for c in chunks])
        self._store.add(chunks, vecs)

    async def search(self, query: str, k: int | None = None) -> list[Chunk]:
        k = k or settings.top_k
        qvec = (await self._llm.embed([query]))[0]
        return self._store.query(qvec, k)

    def count(self) -> int:
        return self._store.count()
