import re

import duckdb
import pandas as pd

FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|CREATE|ATTACH|DETACH|COPY|PRAGMA|EXPORT|IMPORT|CALL|LOAD|INSTALL)\b",
    re.IGNORECASE,
)
FORBIDDEN_TABLES = re.compile(
    r"\b(users|memberships|audit_logs|workspaces|alembic_version)\b",
    re.IGNORECASE,
)


def execute_isolated_sql(
    sql_text: str,
    tables: dict[str, pd.DataFrame],
    max_rows: int = 1000,
) -> dict:
    """
    Execute a read-only SELECT/WITH query inside an isolated in-memory DuckDB instance
    with external access disabled and no access to application auth tables.
    """
    cleaned = (sql_text or "").strip().rstrip(";")
    if not cleaned:
        raise ValueError("SQL query cannot be empty.")

    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        raise ValueError("Only read-only SELECT or WITH queries are permitted.")

    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not permitted.")

    if FORBIDDEN_SQL_KEYWORDS.search(cleaned):
        raise ValueError("Query contains forbidden SQL keyword.")

    if FORBIDDEN_TABLES.search(cleaned):
        raise ValueError("Access to application authentication/system tables is forbidden.")

    con = duckdb.connect(":memory:")
    try:
        con.execute("SET enable_external_access=false")
        con.execute("SET threads=2")
        for tname, df in tables.items():
            safe_name = re.sub(r"[^A-Za-z0-9_]", "_", tname)
            con.register(safe_name, df)

        bounded_sql = f"SELECT * FROM ({cleaned}) AS _piq_sub LIMIT {int(min(max_rows, 10000))}"
        rel = con.execute(bounded_sql)
        res_df = rel.fetchdf()
        return {
            "columns": [str(c) for c in res_df.columns],
            "rows": res_df.fillna("").to_dict(orient="records"),
            "row_count": len(res_df),
            "truncated": len(res_df) >= int(min(max_rows, 10000)),
        }
    finally:
        con.close()
