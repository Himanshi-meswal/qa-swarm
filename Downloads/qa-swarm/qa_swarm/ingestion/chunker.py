"""Split documents into retrieval-sized chunks.

If a loader already produced page-level chunks (PDF), we sub-split any page that
is larger than the target size. Otherwise we window over the raw text.
"""
from __future__ import annotations

from ..config import settings
from ..schemas import Chunk, Document


def _window(text: str, size: int, overlap: int) -> list[str]:
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    out, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        # Try to break on a paragraph/sentence boundary near the end.
        cut = text.rfind("\n", start, end)
        if cut <= start:
            cut = text.rfind(". ", start, end)
        if cut <= start:
            cut = end
        else:
            cut += 1
        out.append(text[start:cut].strip())
        if cut >= len(text):
            break
        start = max(cut - overlap, start + 1)
    return [c for c in out if c]


def chunk_document(doc: Document) -> Document:
    size, overlap = settings.chunk_chars, settings.chunk_overlap
    new_chunks: list[Chunk] = []
    order = 0

    source_chunks = doc.chunks or [
        Chunk(chunk_id=f"{doc.doc_id}-0", doc_id=doc.doc_id, text=doc.text, order=0)
    ]
    for ch in source_chunks:
        pieces = _window(ch.text, size, overlap)
        for j, piece in enumerate(pieces):
            new_chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}-{order}",
                    doc_id=doc.doc_id,
                    text=piece,
                    page=ch.page,
                    order=order,
                )
            )
            order += 1
    doc.chunks = new_chunks
    return doc
