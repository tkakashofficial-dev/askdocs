"""One DuckDB file per browser session holds that session's tables (CSV / Excel uploads).

Layer 2 of SQL safety: queries run on a READ-ONLY connection with enable_external_access=false,
so even a query that slipped past the SQL guard cannot write data or read files from the server.
"""

import datetime as dt
import decimal
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

_NAME = re.compile(r"[^a-z0-9_]+")


class TableError(Exception):
    """A user-facing problem with a table file or a query."""


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    type: str


@dataclass(frozen=True, slots=True)
class TableInfo:
    name: str
    columns: list[Column]
    row_count: int
    sample_rows: list[list[Any]]


@dataclass(frozen=True, slots=True)
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool


def database_path(tables_dir: Path, session_id: str) -> Path:
    # session_id is validated by the API (letters, digits, - and _), so it is safe in a file name.
    return tables_dir / f"{session_id}.duckdb"


def table_name_from_filename(filename: str, existing: set[str]) -> str:
    base = _NAME.sub("_", Path(filename).stem.lower()).strip("_") or "table"
    if base[0].isdigit():
        base = f"t_{base}"
    base = base[:48]
    name, n = base, 2
    while name in existing:
        name, n = f"{base}_{n}", n + 1
    return name


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, dt.date | dt.datetime | dt.time):
        return value.isoformat()
    return str(value)


def list_table_names(db_path: Path) -> set[str]:
    if not db_path.exists():
        return set()
    with duckdb.connect(str(db_path), read_only=True) as con:
        rows = con.execute("SELECT table_name FROM information_schema.tables").fetchall()
    return {str(r[0]) for r in rows}


def import_table(db_path: Path, table_name: str, file_path: Path, max_rows: int) -> int:
    """Load a CSV or Excel file into a new table. Returns the row count."""
    reader = "read_xlsx" if file_path.suffix.lower() == ".xlsx" else "read_csv"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with duckdb.connect(str(db_path)) as con:
            # table_name comes from table_name_from_filename (only a-z, 0-9, _), never raw input.
            con.execute(
                f'CREATE TABLE "{table_name}" AS SELECT * FROM {reader}(?)',  # noqa: S608
                [str(file_path)],
            )
            row = con.execute(f'SELECT count(*) FROM "{table_name}"').fetchone()  # noqa: S608
            count = int(row[0]) if row else 0
            if count > max_rows:
                con.execute(f'DROP TABLE "{table_name}"')
                raise TableError(f"The file has {count} rows. The limit is {max_rows}.")
            if count == 0:
                con.execute(f'DROP TABLE "{table_name}"')
                raise TableError("The file has no data rows.")
            return count
    except duckdb.Error as exc:
        raise TableError("This file could not be read as a table (CSV or XLSX).") from exc


def drop_table(db_path: Path, table_name: str) -> None:
    if not db_path.exists():
        return
    with duckdb.connect(str(db_path)) as con:
        con.execute(f'DROP TABLE IF EXISTS "{table_name}"')


def describe_tables(db_path: Path, names: set[str], sample_size: int = 3) -> list[TableInfo]:
    """Schema + a few sample rows of each table: what the model needs to write correct SQL."""
    if not db_path.exists() or not names:
        return []
    infos: list[TableInfo] = []
    with duckdb.connect(str(db_path), read_only=True) as con:
        for name in sorted(names):
            columns = [
                Column(str(r[0]), str(r[1])) for r in con.execute(f'DESCRIBE "{name}"').fetchall()
            ]
            count_row = con.execute(f'SELECT count(*) FROM "{name}"').fetchone()  # noqa: S608
            sample = con.execute(f'SELECT * FROM "{name}" LIMIT {int(sample_size)}').fetchall()  # noqa: S608
            infos.append(
                TableInfo(
                    name=name,
                    columns=columns,
                    row_count=int(count_row[0]) if count_row else 0,
                    sample_rows=[[_json_safe(v) for v in row] for row in sample],
                )
            )
    return infos


def run_query(db_path: Path, sql: str, timeout_seconds: float, max_rows: int) -> QueryResult:
    """Run an already-validated query in the sandbox, with a time limit."""
    if not db_path.exists():
        raise TableError("No tables have been uploaded in this session.")
    con = duckdb.connect(str(db_path), read_only=True, config={"enable_external_access": False})
    timer = threading.Timer(timeout_seconds, con.interrupt)  # stop slow queries
    timer.start()
    try:
        cursor = con.execute(sql)
        columns = [str(d[0]) for d in cursor.description or []]
        rows = cursor.fetchmany(max_rows + 1)
    except duckdb.InterruptException as exc:
        raise TableError(f"The query took longer than {timeout_seconds:g} seconds.") from exc
    except duckdb.Error as exc:
        raise TableError(f"The query failed: {str(exc).splitlines()[0]}") from exc
    finally:
        timer.cancel()
        con.close()
    return QueryResult(
        columns=columns,
        rows=[[_json_safe(v) for v in row] for row in rows[:max_rows]],
        truncated=len(rows) > max_rows,
    )
