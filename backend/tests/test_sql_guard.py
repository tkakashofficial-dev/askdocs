import pytest

from askdocs.tables.sql_guard import UnsafeSQLError, validate_sql

TABLES = {"sales"}


def test_select_gets_a_limit_added() -> None:
    sql = validate_sql('SELECT "region", SUM("amount") AS total FROM sales GROUP BY 1', TABLES, 50)
    assert sql.endswith("LIMIT 50")


def test_existing_limit_and_ctes_are_kept() -> None:
    sql = validate_sql("WITH t AS (SELECT * FROM sales) SELECT * FROM t LIMIT 3", TABLES)
    assert sql.endswith("LIMIT 3")


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("DROP TABLE sales", "Only SELECT"),
        ("DELETE FROM sales", "Only SELECT"),
        ("SELECT 1; DROP TABLE sales", "one SQL statement"),
        ("COPY sales TO 'out.csv'", "Only SELECT"),
        ("ATTACH 'other.db'", "Only SELECT"),
        ("SELECT * FROM read_csv('C:/secret.csv')", "Table functions"),
        ("SELECT * FROM users", "Unknown table"),
        ("SELECT * FROM sales WHERE id IN (SELECT id FROM secrets)", "Unknown table"),
        ("SELEC * FRM sales", "Only SELECT"),  # typo: parsed as an unknown command
    ],
)
def test_unsafe_sql_is_rejected(sql: str, reason: str) -> None:
    with pytest.raises(UnsafeSQLError, match=reason):
        validate_sql(sql, TABLES)
