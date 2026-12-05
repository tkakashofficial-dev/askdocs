"""Page previews for the document viewer.

The original PDF is kept for the retention period, so the UI can show the real page with the
cited passage highlighted, instead of only the extracted text:
- render_page(): one page as a PNG image
- find_highlights(): where a chunk's text sits on its page, as boxes (fractions of the page size,
  so the browser can draw them on the image at any zoom). With `focus` (the answer sentences
  that cite this chunk) only the chunk sentences sharing the most words with it are marked, so
  the highlight shows the exact lines the answer used, not the whole 400-token chunk.
"""

import re
import uuid
from pathlib import Path

import pymupdf

RENDER_ZOOM = 2.0  # 144 dpi: sharp on high-density screens
MIN_PHRASE_CHARS = 12
MAX_PHRASES = 60

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 as fractions of page width / height

_MARKUP = re.compile(r"[*_`#>|]+")  # Markdown symbols added by the parser, not in the PDF
_SENTENCE_BREAK = re.compile(r"(?<=[.!?;:])\s+|\n+")
_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "per",
        "that",
        "the",
        "their",
        "this",
        "to",
        "was",
        "were",
        "will",
        "with",
        "you",
        "your",
        "all",
        "any",
        "can",
        "may",
        "must",
        "not",
        "no",
    ]
)


def stored_pdf_path(pdf_dir: Path, document_id: uuid.UUID) -> Path:
    return pdf_dir / f"{document_id}.pdf"


def delete_stored_pdf(pdf_dir: Path, document_id: uuid.UUID) -> None:
    stored_pdf_path(pdf_dir, document_id).unlink(missing_ok=True)


def render_page(path: Path, page_number: int, zoom: float = RENDER_ZOOM) -> bytes:
    with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
        page = pdf[page_number - 1]
        matrix = pymupdf.Matrix(zoom, zoom)  # type: ignore[no-untyped-call]
        pixmap = page.get_pixmap(matrix=matrix, alpha=False)
        return bytes(pixmap.tobytes("png"))


def _phrases(text: str) -> list[str]:
    """Split a chunk into sentence-sized phrases that can be searched for on the page."""
    plain = _MARKUP.sub(" ", text)
    phrases = [" ".join(part.split()) for part in _SENTENCE_BREAK.split(plain)]
    return [p for p in phrases if len(p) >= MIN_PHRASE_CHARS][:MAX_PHRASES]


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 1 and w not in _STOPWORDS}


def _focus(phrases: list[str], focus: str | None) -> list[str]:
    """Keep the phrases that share the most words with the answer (all of them if unclear)."""
    target = _words(focus or "")
    if not target:
        return phrases
    scores = [len(_words(p) & target) for p in phrases]
    best = max(scores, default=0)
    if best < 2:
        return phrases
    return [p for p, score in zip(phrases, scores, strict=True) if score >= max(2, best * 0.6)]


def _search(page: pymupdf.Page, phrase: str) -> list[pymupdf.Rect]:
    # search_for matches across line breaks and joins hyphenated words, like our cleaning step.
    rects: list[pymupdf.Rect] = page.search_for(phrase)
    if rects:
        return rects
    words = phrase.split()
    if len(words) >= 10:
        # A long sentence may differ slightly in the middle (spacing, symbols): try both ends.
        head: list[pymupdf.Rect] = page.search_for(" ".join(words[:6]))
        tail: list[pymupdf.Rect] = page.search_for(" ".join(words[-6:]))
        return head + tail
    return []


def find_highlights(path: Path, page_number: int, text: str, focus: str | None = None) -> list[Box]:
    with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
        page = pdf[page_number - 1]
        width, height = page.rect.width, page.rect.height
        boxes: dict[Box, None] = {}  # dict keeps insertion order and removes duplicates
        for phrase in _focus(_phrases(text), focus):
            for r in _search(page, phrase):
                box = (
                    round(r.x0 / width, 4),
                    round(r.y0 / height, 4),
                    round(r.x1 / width, 4),
                    round(r.y1 / height, 4),
                )
                boxes[box] = None
    return sorted(boxes, key=lambda b: (b[1], b[0]))
