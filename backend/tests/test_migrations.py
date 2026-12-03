"""The migration creates the tables and indexes, and can be rolled back."""

import asyncio
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.integration


def _alembic_config(database_url: str) -> Config:
    cfg = Config(file_=BACKEND_DIR / "alembic.ini", toml_file=BACKEND_DIR / "pyproject.toml")
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


async def _fetch(database_url: str, sql: str) -> list[str]:
    dsn = make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    conn = await asyncpg.connect(dsn)
    try:
        return [row[0] for row in await conn.fetch(sql)]
    finally:
        await conn.close()


def test_upgrade_creates_tables_and_indexes(test_database_url: str) -> None:
    command.upgrade(_alembic_config(test_database_url), "head")

    tables = asyncio.run(
        _fetch(test_database_url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    )
    assert {"documents", "chunks"} <= set(tables)

    index_defs = asyncio.run(
        _fetch(test_database_url, "SELECT indexdef FROM pg_indexes WHERE tablename = 'chunks'")
    )
    assert any("USING hnsw" in d and "vector_cosine_ops" in d for d in index_defs)
    assert any("USING gin" in d and "tsv" in d for d in index_defs)


def test_downgrade_removes_tables(test_database_url: str) -> None:
    cfg = _alembic_config(test_database_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")

    tables = asyncio.run(
        _fetch(test_database_url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    )
    assert "documents" not in tables
    assert "chunks" not in tables
