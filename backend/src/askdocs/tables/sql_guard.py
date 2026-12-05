"""Validate model-written SQL before it runs. Layer 1 of 2 (layer 2: DuckDB sandbox in store.py).

Rules:
- exactly one statement, and it must be a query (SELECT / WITH / UNION ...)
- no writes or admin commands anywhere inside it (INSERT, DROP, COPY, ATTACH, PRAGMA, ...)
- every table must be one of this session's tables (or a name defined in its own WITH clause);
  table functions such as read_csv('C:/secret.csv') are rejected
- a LIMIT is added if the query has none
"""

import sqlglot
from sqlglot import exp

_FORBIDDEN = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Copy,
    exp.Attach,
    exp.Detach,
    exp.Pragma,
    exp.Set,
    exp.Command,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
)


class UnsafeSQLError(ValueError):
    """The SQL breaks a safety rule. The message explains which one."""


def validate_sql(sql: str, allowed_tables: set[str], row_limit: int = 200) -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSQLError(f"SQL could not be parsed: {exc}") from exc
    if len(statements) != 1:
        raise UnsafeSQLError("Exactly one SQL statement is allowed.")
    statement = statements[0]
    if not isinstance(statement, exp.Query):
        raise UnsafeSQLError("Only SELECT queries are allowed.")
    for node in statement.walk():
        if isinstance(node, _FORBIDDEN):
            raise UnsafeSQLError(f"{type(node).__name__} is not allowed.")

    cte_names = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}
    allowed = {t.lower() for t in allowed_tables} | cte_names
    for table in statement.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise UnsafeSQLError("Table functions (like read_csv) are not allowed.")
        if table.name.lower() not in allowed:
            raise UnsafeSQLError(f"Unknown table: {table.name}")

    if statement.args.get("limit") is None:
        statement = statement.limit(row_limit)
    return statement.sql(dialect="duckdb")
