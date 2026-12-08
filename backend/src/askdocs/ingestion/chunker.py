"""Split page text into overlapping chunks that fit the embedding model.

How it works:
1. Break each page into "units": paragraphs; a paragraph that is too long becomes sentences;
   a sentence that is too long becomes word windows.
2. Pack units into a chunk until the next unit would pass max_tokens.
3. Start the next chunk with the last units of the previous one (up to overlap_tokens),
   so a sentence near a border is found in both chunks.

Chunks never cross a page boundary, so every chunk has exactly one page number for citations.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from askdocs.ingestion.pdf_parser import PageText

TokenCounter = Callable[[str], int]

# Measured in eval/retrieval_eval.py (45 questions on the sample files, Dec 2026): 200-token
# chunks found the right page in the top 5 for 98% of questions with hybrid search, 400-token
# chunks for 84%. Smaller chunks also mean fewer tokens per answer.
CHUNK_TOKENS = 200
OVERLAP_TOKENS = 30

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True, slots=True)
class TextChunk:
    page_number: int
    chunk_index: int  # position in the whole document, starting at 0
    content: str


def _split_words(text: str, count: TokenCounter, max_tokens: int) -> list[str]:
    windows: list[str] = []
    current: list[str] = []
    for word in text.split():
        if current and count(" ".join([*current, word])) > max_tokens:
            windows.append(" ".join(current))
            current = []
        current.append(word)
    if current:
        windows.append(" ".join(current))
    return windows


def _split_units(text: str, count: TokenCounter, max_tokens: int) -> list[str]:
    units: list[str] = []
    for paragraph in _PARAGRAPH_BREAK.split(text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if count(paragraph) <= max_tokens:
            units.append(paragraph)
            continue
        for sentence in _SENTENCE_END.split(paragraph):
            if count(sentence) <= max_tokens:
                units.append(sentence)
            else:
                units.extend(_split_words(sentence, count, max_tokens))
    return units


def _pack(units: Sequence[str], count: TokenCounter, max_tokens: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for unit in units:
        unit_tokens = count(unit)
        if current and current_tokens + unit_tokens > max_tokens:
            chunks.append("\n\n".join(current))
            # Carry the tail of this chunk into the next one.
            tail: list[str] = []
            tail_tokens = 0
            for previous in reversed(current):
                previous_tokens = count(previous)
                if tail_tokens + previous_tokens > overlap:
                    break
                tail.insert(0, previous)
                tail_tokens += previous_tokens
            current, current_tokens = tail, tail_tokens
            if current_tokens + unit_tokens > max_tokens:
                current, current_tokens = [], 0
        current.append(unit)
        current_tokens += unit_tokens
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def chunk_pages(
    pages: Sequence[PageText],
    count_tokens: TokenCounter,
    *,
    max_tokens: int = CHUNK_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
) -> list[TextChunk]:
    if not 0 <= overlap_tokens < max_tokens:
        raise ValueError("overlap_tokens must be at least 0 and smaller than max_tokens")

    result: list[TextChunk] = []
    for page in pages:
        units = _split_units(page.text, count_tokens, max_tokens)
        for content in _pack(units, count_tokens, max_tokens, overlap_tokens):
            result.append(TextChunk(page.page_number, len(result), content))
    return result
