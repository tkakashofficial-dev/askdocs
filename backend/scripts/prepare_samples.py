"""Process the sample PDFs into the live database once, from this PC.

Why: the free host has 0.1 CPU. Parsing the 38-page sample law with the layout model takes about
10 minutes there. This PC does it in under a minute, so the live server only copies the finished
chunks for each visitor (askdocs/samples.py), which is instant.

Run from backend/ (after CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN and NEON_DATABASE_URL are in
the repo's .env file):

    uv run python scripts/prepare_samples.py            # migrations + missing templates
    uv run python scripts/prepare_samples.py --rebuild  # delete the templates and build them again

The embeddings come from Cloudflare Workers AI, the same model the live server uses for questions,
so stored vectors and question vectors match. The connection string is never printed.
"""

import argparse
import asyncio
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


def database_url(env_name: str) -> str:
    """The target database: from the environment or the repo's .env file."""
    values = {**dotenv_values(REPO_ROOT / ".env"), **os.environ}
    url = values.get(env_name)
    if not url:
        raise SystemExit(f"{env_name} is not set. Add it to the .env file at the repo root.")
    return url


async def prepare(rebuild: bool) -> None:
    # Imported here: settings are read once, after DATABASE_URL and the providers are set.
    from sqlalchemy import delete, func, select

    from askdocs.config import get_settings
    from askdocs.db.models import Chunk, Document, DocumentStatus
    from askdocs.db.session import create_engine, create_session_factory
    from askdocs.embeddings import build_embedder
    from askdocs.ingestion.pdf_parser import set_layout
    from askdocs.samples import TEMPLATE_SESSION_ID, warm_templates

    settings = get_settings()
    set_layout(True)  # best quality: this PC has the CPU for the layout model
    embedder = build_embedder(settings)
    engine = create_engine(settings.database_url)
    factory = create_session_factory(engine)
    try:
        if rebuild:
            async with factory() as db:
                await db.execute(delete(Chunk).where(Chunk.session_id == TEMPLATE_SESSION_ID))
                await db.execute(delete(Document).where(Document.session_id == TEMPLATE_SESSION_ID))
                await db.commit()
            print("Deleted the old templates.")
        started = time.perf_counter()
        with tempfile.TemporaryDirectory() as pdf_dir:
            # The PDF copies are not needed here: the live server restores them from backend/demo.
            await warm_templates(
                factory, embedder, settings.demo_dir, Path(pdf_dir), settings.max_pdf_pages
            )
        async with factory() as db:
            rows = await db.execute(
                select(Document.filename, Document.status, func.count(Chunk.id))
                .outerjoin(Chunk, Chunk.document_id == Document.id)
                .where(Document.session_id == TEMPLATE_SESSION_ID)
                .group_by(Document.filename, Document.status)
            )
            found = list(rows)
    finally:
        await engine.dispose()

    print(f"Done in {time.perf_counter() - started:.0f} s. Templates in {TEMPLATE_SESSION_ID}:")
    for filename, status, chunks in found:
        print(f"  {filename}: {status}, {chunks} chunks")
    if not found or any(status != DocumentStatus.READY for _, status, _ in found):
        raise SystemExit("Some sample files are not ready. See the warnings above.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Process the sample PDFs into the live database.")
    parser.add_argument("--rebuild", action="store_true", help="delete and rebuild the templates")
    parser.add_argument(
        "--database-env",
        default="NEON_DATABASE_URL",
        help="name of the variable that holds the target connection string",
    )
    args = parser.parse_args()

    url = database_url(args.database_env)
    os.environ["DATABASE_URL"] = url
    # Same providers as the live server (render.yaml).
    os.environ["EMBEDDING_PROVIDER"] = "cloudflare"
    print(f"Target database host: {urlsplit(url).hostname}")

    # Create or update the tables first (the live server also does this when it starts).
    from alembic import command
    from alembic.config import Config

    config = Config(file_=BACKEND_DIR / "alembic.ini", toml_file=BACKEND_DIR / "pyproject.toml")
    command.upgrade(config, "head")

    asyncio.run(prepare(args.rebuild))


if __name__ == "__main__":
    main()
