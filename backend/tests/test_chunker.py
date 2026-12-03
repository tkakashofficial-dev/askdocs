from itertools import pairwise

import pytest

from askdocs.ingestion.chunker import chunk_pages
from askdocs.ingestion.pdf_parser import PageText


def words(text: str) -> int:
    return len(text.split())


def sentence(i: int) -> str:
    return f"Sentence number {i} has exactly seven words."  # 7 words


def test_short_page_is_one_chunk() -> None:
    chunks = chunk_pages([PageText(1, "Hello world.")], words, max_tokens=50, overlap_tokens=10)
    assert [(c.page_number, c.chunk_index, c.content) for c in chunks] == [(1, 0, "Hello world.")]


def test_chunks_respect_max_tokens_and_overlap() -> None:
    text = " ".join(sentence(i) for i in range(20))  # one long paragraph, 140 words
    chunks = chunk_pages([PageText(1, text)], words, max_tokens=30, overlap_tokens=10)

    assert len(chunks) > 1
    assert all(words(c.content) <= 30 for c in chunks)
    # The last sentence of each chunk starts the next chunk (overlap).
    for first, second in pairwise(chunks):
        last_sentence = first.content.split("\n\n")[-1]
        assert second.content.startswith(last_sentence)
    # Nothing is lost: every sentence appears in some chunk.
    joined = " ".join(c.content for c in chunks)
    assert all(sentence(i) in joined for i in range(20))


def test_chunks_keep_page_numbers_and_global_index() -> None:
    pages = [PageText(1, "Page one text."), PageText(2, ""), PageText(3, "Page three text.")]
    chunks = chunk_pages(pages, words, max_tokens=50, overlap_tokens=5)
    assert [(c.page_number, c.chunk_index) for c in chunks] == [(1, 0), (3, 1)]


def test_very_long_sentence_is_split_by_words() -> None:
    text = " ".join(["word"] * 95)  # no sentence breaks at all
    chunks = chunk_pages([PageText(1, text)], words, max_tokens=40, overlap_tokens=0)
    assert [words(c.content) for c in chunks] == [40, 40, 15]


def test_invalid_overlap_is_rejected() -> None:
    with pytest.raises(ValueError, match="overlap_tokens"):
        chunk_pages([], words, max_tokens=10, overlap_tokens=10)
