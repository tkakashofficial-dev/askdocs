"""Shared test fixtures."""

import asyncio
from collections.abc import AsyncIterator, Iterator

import asyncpg
import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.config import get_settings
from askdocs.db.session import create_engine, create_session_factory

TEST_DB_NAME = "askdocs_test"


async def _recreate_database(admin_dsn: str, name: str) -> None:
    conn = await asyncpg.connect(admin_dsn)
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await conn.execute(f'CREATE DATABASE "{name}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def test_database_url() -> Iterator[str]:
    """A fresh, empty askdocs_test database on the local Postgres. Skips if it is not running."""
    app_url = make_url(get_settings().database_url)
    admin_dsn = app_url.set(drivername="postgresql").render_as_string(hide_password=False)
    try:
        asyncio.run(_recreate_database(admin_dsn, TEST_DB_NAME))
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres not reachable ({exc}). Start it: docker compose up -d db")
    yield app_url.set(database=TEST_DB_NAME).render_as_string(hide_password=False)


@pytest.fixture
def migrated_database_url(test_database_url: str) -> str:
    """The test database at the latest migration, with all rows removed."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(file_=backend_dir / "alembic.ini", toml_file=backend_dir / "pyproject.toml")
    cfg.set_main_option("sqlalchemy.url", test_database_url)
    command.upgrade(cfg, "head")

    async def _truncate() -> None:
        dsn = make_url(test_database_url).set(drivername="postgresql")
        conn = await asyncpg.connect(dsn.render_as_string(hide_password=False))
        try:
            await conn.execute("TRUNCATE documents, chunks, chat_events")
        finally:
            await conn.close()

    asyncio.run(_truncate())
    return test_database_url


@pytest.fixture
async def db_session(migrated_database_url: str) -> AsyncIterator[AsyncSession]:
    engine = create_engine(migrated_database_url)
    async with create_session_factory(engine)() as session:
        yield session
    await engine.dispose()
