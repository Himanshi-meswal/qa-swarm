"""Turn PDF / DOCX / TXT / MD files on disk into Document objects.

PDF uses PyMuPDF (fitz) for reliable text extraction with page numbers.
DOCX uses python-docx. Both degrade gracefully if a library is missing so the
import never hard-fails in environments where only one format is needed.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ..schemas import Chunk, Document


def _doc_id(path: str) -> str:
    return hashlib.md5(path.encode()).hexdigest()[:10]


def load_pdf(path: str) -> Document:
    import fitz  # PyMuPDF

    doc_id = _doc_id(path)
    chunks: list[Chunk] = []
    parts: list[str] = []
    with fitz.open(path) as pdf:
        for i, page in enumerate(pdf, start=1):
            text = page.get_text("text").strip()
            if not text:
                continue
            parts.append(text)
            chunks.append(
                Chunk(chunk_id=f"{doc_id}-p{i}", doc_id=doc_id, text=text,
                      page=i, order=i)
            )
        n_pages = pdf.page_count
    return Document(doc_id=doc_id, filename=os.path.basename(path),
                    text="\n\n".join(parts), chunks=chunks, n_pages=n_pages)


def load_docx(path: str) -> Document:
    import docx  # python-docx

    doc_id = _doc_id(path)
    d = docx.Document(path)
    paras = [p.text.strip() for p in d.paragraphs if p.text.strip()]
    # Capture table cells too — reports often hide numbers in tables.
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                paras.append(" | ".join(cells))
    text = "\n".join(paras)
    return Document(doc_id=doc_id, filename=os.path.basename(path), text=text)


def load_text(path: str) -> Document:
    doc_id = _doc_id(path)
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    return Document(doc_id=doc_id, filename=os.path.basename(path), text=text)


def load_xlsx(path: str) -> Document:
    from openpyxl import load_workbook

    doc_id = _doc_id(path)
    wb = load_workbook(path)
    lines = []
    for sheet in wb.sheetnames:
        ws = wb[sheet]
        lines.append(f"Sheet: {sheet}")
        for row in ws.iter_rows(values_only=True):
            cells = [str(c).strip() for c in row if c is not None]
            if cells:
                lines.append(" | ".join(cells))
    text = "\n".join(lines)
    return Document(doc_id=doc_id, filename=os.path.basename(path), text=text)


def load_document(path: str) -> Document:
    ext = Path(path).suffix.lower()
    if ext == ".pdf":
        return load_pdf(path)
    if ext in (".docx",):
        return load_docx(path)
    if ext in (".txt", ".md"):
        return load_text(path)
    if ext == ".xlsx":
        return load_xlsx(path)
    raise ValueError(f"Unsupported file type: {ext} ({path})")
