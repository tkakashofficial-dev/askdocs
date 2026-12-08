"""Real FastEmbed model (downloads ~130 MB on first run)."""

import math

import pytest

from askdocs.config import get_settings
from askdocs.embeddings import EMBED_BATCH_SIZE, FastEmbedEmbedder

pytestmark = pytest.mark.slow


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


@pytest.fixture(scope="module")
def embedder() -> FastEmbedEmbedder:
    return FastEmbedEmbedder(cache_dir=get_settings().models_cache_dir)


def test_vectors_have_384_dimensions(embedder: FastEmbedEmbedder) -> None:
    assert embedder.dim == 384
    assert len(embedder.embed_query("annual leave")) == 384


def test_similar_meaning_scores_higher(embedder: FastEmbedEmbedder) -> None:
    query = embedder.embed_query("How many vacation days do employees get?")
    leave, unrelated = embedder.embed_documents(
        [
            "Workers are entitled to 30 days of annual leave per year.",
            "The company headquarters is located near the airport.",
        ]
    )
    assert cosine(query, leave) > cosine(query, unrelated)


def test_counts_tokens(embedder: FastEmbedEmbedder) -> None:
    assert embedder.count_tokens("hello world") == 2
    assert embedder.count_tokens("word " * 1000) == 1000  # no truncation at 512


def test_documents_are_embedded_in_small_batches(
    embedder: FastEmbedEmbedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    # FastEmbed's default batch of 256 peaked at ~1.9 GB for 200 chunks; small batches keep the
    # API inside a small container.
    seen: list[int] = []
    original = embedder._model.passage_embed

    def spy(texts: list[str], **kwargs: int) -> object:
        seen.append(kwargs["batch_size"])
        return original(texts, **kwargs)

    monkeypatch.setattr(embedder._model, "passage_embed", spy)

    vectors = embedder.embed_documents(["annual leave"] * 3)

    assert seen == [EMBED_BATCH_SIZE] and EMBED_BATCH_SIZE <= 32
    assert len(vectors) == 3
