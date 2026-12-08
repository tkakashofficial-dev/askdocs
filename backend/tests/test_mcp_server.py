"""MCP server tools against the real Postgres, with a fake embedder and small sample files."""

from pathlib import Path

import pytest

from askdocs.config import Settings
from askdocs.db.session import create_engine, create_session_factory
from askdocs.mcp_server import LOCAL_SAMPLES_SESSION, Workspace
from tests.helpers import FakeEmbedder
from tests.test_api import small_sample_files

pytestmark = pytest.mark.integration


@pytest.fixture
async def ws(migrated_database_url: str, tmp_path: Path) -> Workspace:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=migrated_database_url,
        pdf_dir=tmp_path / "pdfs",
        tables_dir=tmp_path / "tables",
        demo_dir=small_sample_files(tmp_path / "samples"),
    )
    factory = create_session_factory(create_engine(migrated_database_url))
    workspace = Workspace(settings, factory, FakeEmbedder(), LOCAL_SAMPLES_SESSION)
    await workspace.ensure_samples()
    await workspace.ensure_samples()  # a second start must not add the files again
    return workspace


async def test_lists_the_sample_files_and_table_schema(ws: Workspace) -> None:
    files = await ws.list_files()
    assert sorted(f["file"] for f in files) == [
        "brightline-handbook.pdf",
        "brightline-leave-records.csv",
        "uae-labour-law.pdf",
    ]
    (schema,) = await ws.table_schemas()
    assert schema["table"] == "brightline_leave_records"
    assert set(schema["columns"]) == {"employee", "days"}


async def test_search_returns_passages_with_file_and_page(ws: Workspace) -> None:
    results = await ws.search_documents("annual leave", k=3)
    assert results
    assert {"file", "page", "text", "score"} <= set(results[0])


async def test_run_sql_is_read_only_and_guarded(ws: Workspace) -> None:
    ok = await ws.run_sql('SELECT "employee", "days" FROM brightline_leave_records')
    assert ok["rows"] == [["Ana", 3]]
    blocked = await ws.run_sql("DROP TABLE brightline_leave_records")
    assert "error" in blocked
    unknown = await ws.run_sql("SELECT * FROM secrets")
    assert "error" in unknown
