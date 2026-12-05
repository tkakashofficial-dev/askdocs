from pathlib import Path

import duckdb
import pytest

from askdocs.tables.store import (
    TableError,
    describe_tables,
    import_table,
    list_table_names,
    run_query,
    table_name_from_filename,
)

CSV = "region,month,amount\nNorth,2024-01,100.5\nSouth,2024-01,80\nNorth,2024-02,120\n"


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    csv = tmp_path / "Sales 2024.csv"
    csv.write_text(CSV, encoding="utf-8")
    path = tmp_path / "session.duckdb"
    assert import_table(path, "sales_2024", csv, max_rows=1000) == 3
    return path


def test_table_names_are_safe_and_unique() -> None:
    assert table_name_from_filename("Sales 2024 (final).csv", set()) == "sales_2024_final"
    assert table_name_from_filename("2024.xlsx", set()) == "t_2024"
    assert table_name_from_filename("data.csv", {"data"}) == "data_2"


def test_import_describe_and_query(db_path: Path) -> None:
    assert list_table_names(db_path) == {"sales_2024"}
    (info,) = describe_tables(db_path, {"sales_2024"})
    assert [c.name for c in info.columns] == ["region", "month", "amount"]
    assert info.row_count == 3

    result = run_query(
        db_path,
        "SELECT region, SUM(amount) AS total FROM sales_2024 GROUP BY region ORDER BY region",
        timeout_seconds=5,
        max_rows=10,
    )
    assert result.columns == ["region", "total"]
    assert result.rows == [["North", 220.5], ["South", 80.0]]
    assert result.truncated is False


def test_query_connection_is_read_only_and_sandboxed(db_path: Path) -> None:
    with pytest.raises(TableError):
        run_query(db_path, "DELETE FROM sales_2024", timeout_seconds=5, max_rows=10)
    with pytest.raises(TableError):
        run_query(
            db_path, "SELECT * FROM read_csv('pyproject.toml')", timeout_seconds=5, max_rows=10
        )
    with duckdb.connect(str(db_path), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM sales_2024").fetchone() == (3,)


def test_slow_query_is_stopped(db_path: Path) -> None:
    slow = "SELECT count(*) FROM range(1000000000) a, range(1000) b"
    with pytest.raises(TableError, match="longer than"):
        run_query(db_path, slow, timeout_seconds=0.5, max_rows=10)


def test_results_are_capped(db_path: Path) -> None:
    result = run_query(db_path, "SELECT * FROM sales_2024", timeout_seconds=5, max_rows=2)
    assert len(result.rows) == 2
    assert result.truncated is True


def test_empty_or_broken_files_are_rejected(tmp_path: Path) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_text("a,b\n", encoding="utf-8")
    with pytest.raises(TableError, match="no data rows"):
        import_table(tmp_path / "s.duckdb", "empty", empty, max_rows=10)
