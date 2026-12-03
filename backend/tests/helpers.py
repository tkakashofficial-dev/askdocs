"""Test helpers: tiny PDFs and a fake embedder (fast, no model download)."""

import hashlib
from collections.abc import Sequence
from pathlib import Path

import pymupdf


def make_pdf(path: Path, pages: Sequence[str]) -> Path:
    """Write a PDF with one page per string."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(72, 72, 540, 770), text, fontsize=11)
    doc.save(path)
    doc.close()
    return path


class FakeEmbedder:
    """Deterministic vectors from a hash. Counts tokens as words."""

    dim = 384

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode()).digest()
        return [digest[i % len(digest)] / 255 for i in range(self.dim)]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def count_tokens(self, text: str) -> int:
        return len(text.split())


def one_hot(index: int, dim: int = 384, value: float = 1.0) -> list[float]:
    """A vector with `value` at one position and 0 elsewhere."""
    vector = [0.0] * dim
    vector[index] = value
    return vector


class StubEmbedder(FakeEmbedder):
    """Returns a fixed query vector, so tests control the vector ranking exactly."""

    def __init__(self, query_vector: list[float]) -> None:
        self.query_vector = query_vector

    def embed_query(self, text: str) -> list[float]:
        return self.query_vector
