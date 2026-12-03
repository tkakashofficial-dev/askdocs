"""Ingest a real PDF with the real embedding model, then ask a question in other words."""

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.config import get_settings
from askdocs.embeddings import FastEmbedEmbedder
from askdocs.ingestion.pipeline import ingest_pdf
from askdocs.retrieval.search import search
from tests.helpers import make_pdf

pytestmark = [pytest.mark.integration, pytest.mark.slow]


async def test_question_in_different_words_finds_the_right_page(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    embedder = FastEmbedEmbedder(cache_dir=get_settings().models_cache_dir)
    pdf = make_pdf(
        tmp_path / "labour.pdf",
        [
            "Article 1. Every worker is entitled to 30 days of paid annual leave per year.",
            "Article 2. The probation period must not exceed six months.",
            "Article 3. Overtime is paid at 125 percent of the normal wage.",
        ],
    )
    await ingest_pdf(
        db_session, session_id="s1", filename="labour.pdf", path=pdf, embedder=embedder
    )

    # "vacation" never appears in the PDF; vector search has to match it to "annual leave".
    results = await search(
        db_session, query="How many vacation days do I get?", session_id="s1", embedder=embedder
    )

    assert results[0].page == 1
    assert results[0].filename == "labour.pdf"
