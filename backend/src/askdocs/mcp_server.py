"""AskDocs as an MCP server: Claude Desktop (or any MCP client) can search the documents and query
the tables, using the same safe code as the web app.

Tools:
- list_files: the PDFs and tables in the session
- search_documents(query, k): hybrid search; passages come with file name and page for citing
- run_sql(sql): one SELECT, checked by the SQL guard, run read-only in DuckDB with a time limit

Which files: set ASKDOCS_SESSION_ID to the session id the web app keeps in your browser to use
the files you uploaded there. Without it, a local session with the sample files is created on
the first call.

MCP (Model Context Protocol) is a standard way to give AI apps tools: the client starts this
program and talks to it over stdin/stdout (JSON-RPC). C#: like exposing a small Web API that any
AI assistant knows how to call, without writing a client for each one.

Run: cd backend && uv run askdocs-mcp
"""

import asyncio
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.config import Settings, get_settings
from askdocs.db.models import Document, DocumentKind, DocumentStatus
from askdocs.db.session import create_engine, create_session_factory
from askdocs.embeddings import Embedder, build_embedder
from askdocs.ingestion.pipeline import ingest_pdf
from askdocs.ingestion.tables import run_table_job
from askdocs.retrieval.search import search
from askdocs.samples import SAMPLE_FILES, clone_pdf, find_template
from askdocs.tables.sql_guard import UnsafeSQLError, validate_sql
from askdocs.tables.store import TableError, database_path, describe_tables, run_query

LOCAL_SAMPLES_SESSION = "mcp-local-samples"


@dataclass
class Workspace:
    """Everything the tools need: settings, database, embedder and the session to read."""

    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]
    embedder: Embedder
    session_id: str

    async def ready_documents(self) -> list[Document]:
        async with self.session_factory() as db:
            rows = await db.scalars(
                select(Document)
                .where(
                    Document.session_id == self.session_id,
                    Document.status == DocumentStatus.READY,
                )
                .order_by(Document.created_at)
            )
            return list(rows)

    async def ensure_samples(self) -> None:
        """Load the sample files into this session once (PDFs copied from the app's template)."""
        async with self.session_factory() as db:
            existing = set(
                await db.scalars(
                    select(Document.filename).where(Document.session_id == self.session_id)
                )
            )
            for name in SAMPLE_FILES:
                if name in existing:
                    continue
                path = self.settings.demo_dir / name
                if name.endswith(".pdf"):
                    template = await find_template(db, name)
                    copied = (
                        await clone_pdf(
                            db,
                            template,
                            self.session_id,
                            self.settings.pdf_dir,
                            self.settings.demo_dir,
                        )
                        if template
                        else None
                    )
                    if copied is None:
                        await ingest_pdf(
                            db,
                            session_id=self.session_id,
                            filename=name,
                            path=path,
                            embedder=self.embedder,
                        )
                    continue
                document = Document(
                    session_id=self.session_id, filename=name, kind=DocumentKind.TABLE
                )
                db.add(document)
                await db.commit()
                # run_table_job deletes the file it imports, so give it a temporary copy.
                temp = Path(tempfile.mkdtemp()) / name
                shutil.copyfile(path, temp)
                await run_table_job(
                    self.session_factory,
                    document.id,
                    temp,
                    self.settings.tables_dir,
                    self.settings.max_table_rows,
                )

    async def list_files(self) -> list[dict[str, Any]]:
        return [
            {
                "file": d.filename,
                "kind": d.kind,
                "pages": d.page_count,
                "table": d.table_name,
                "rows": d.row_count,
            }
            for d in await self.ready_documents()
        ]

    async def search_documents(self, query: str, k: int = 5) -> list[dict[str, Any]]:
        async with self.session_factory() as db:
            results = await search(
                db,
                query=query,
                session_id=self.session_id,
                embedder=self.embedder,
                k=max(1, min(k, 10)),
            )
        return [
            {"file": r.filename, "page": r.page, "text": r.content, "score": round(r.score, 4)}
            for r in results
        ]

    async def table_schemas(self) -> list[dict[str, Any]]:
        names = {
            d.table_name
            for d in await self.ready_documents()
            if d.kind == DocumentKind.TABLE and d.table_name
        }
        tables_db = database_path(self.settings.tables_dir, self.session_id)
        infos = await asyncio.to_thread(describe_tables, tables_db, names)
        return [
            {
                "table": t.name,
                "rows": t.row_count,
                "columns": {c.name: c.type for c in t.columns},
                "sample_rows": t.sample_rows,
            }
            for t in infos
        ]

    async def run_sql(self, sql: str) -> dict[str, Any]:
        tables = {t["table"] for t in await self.table_schemas()}
        try:
            safe_sql = validate_sql(sql, tables, self.settings.sql_max_rows)
            result = await asyncio.to_thread(
                run_query,
                database_path(self.settings.tables_dir, self.session_id),
                safe_sql,
                self.settings.sql_timeout_seconds,
                self.settings.sql_max_rows,
            )
        except (UnsafeSQLError, TableError) as exc:
            return {"error": str(exc)}
        return {
            "sql": safe_sql,
            "columns": result.columns,
            "rows": result.rows,
            "truncated": result.truncated,
        }


_workspace: Workspace | None = None


async def workspace() -> Workspace:
    """Created on the first tool call (loading the embedding model takes a few seconds)."""
    global _workspace
    if _workspace is None:
        settings = get_settings()
        session_id = os.environ.get("ASKDOCS_SESSION_ID") or LOCAL_SAMPLES_SESSION
        embedder = await asyncio.to_thread(build_embedder, settings)
        factory = create_session_factory(create_engine(settings.database_url))
        _workspace = Workspace(settings, factory, embedder, session_id)
        if session_id == LOCAL_SAMPLES_SESSION:
            await _workspace.ensure_samples()
    return _workspace


server = MCPServer(
    name="askdocs",
    instructions=(
        "Search the user's documents and query their tables. Cite passages as (file, page). "
        "Call list_files first; for tables, check the schema in list_files' table_schemas."
    ),
)


@server.tool()
async def list_files() -> dict[str, Any]:
    """List the PDFs and tables available, with each table's columns and sample rows."""
    ws = await workspace()
    return {"files": await ws.list_files(), "table_schemas": await ws.table_schemas()}


@server.tool()
async def search_documents(query: str, k: int = 5) -> list[dict[str, Any]]:
    """Hybrid (meaning + keyword) search in the PDFs. Returns passages with file and page."""
    return await (await workspace()).search_documents(query, k)


@server.tool()
async def run_sql(sql: str) -> dict[str, Any]:
    """Run one read-only DuckDB SELECT on the tables (max 200 rows, 5 second limit).

    Quote column names with double quotes. Use list_files to see the tables and columns.
    """
    return await (await workspace()).run_sql(sql)


def main() -> None:
    server.run()  # stdio transport


if __name__ == "__main__":
    main()
