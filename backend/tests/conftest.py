"""Shared test fixtures."""

import asyncio
from collections.abc import Iterator

import asyncpg
import pytest
from sqlalchemy.engine import make_url

from askdocs.config import get_settings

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
