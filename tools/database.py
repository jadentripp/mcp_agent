"""Personal SQLite database for structured agent memory and data."""

import re
import sqlite3

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

from tools.agent_schema import DB_PATH, ensure_schema, get_connection
from tools.audit import write_audit

mcp = FastMCP("Database")


def _connect() -> sqlite3.Connection:
    ensure_schema()
    return get_connection()


def _is_read_only_sql(sql: str) -> bool:
    normalized = sql.strip().lower().lstrip("(")
    return normalized.startswith("select") or normalized.startswith("with")


@mcp.tool("query")
async def db_query(
    sql: str,
    limit: int = 500,
    ctx: Context = CurrentContext(),
) -> dict:
    """Run a read-only SQL query (SELECT or WITH). Returns rows as dicts.

    Use for inspecting data. For INSERT/UPDATE/DELETE/CREATE use db_execute.
    """
    if not _is_read_only_sql(sql):
        return {
            "error": "db_query only allows SELECT/WITH statements. Use db_execute for writes.",
        }
    try:
        with _connect() as conn:
            cursor = conn.execute(sql)
            rows = cursor.fetchmany(limit)
            columns = [d[0] for d in cursor.description] if cursor.description else []
            data = [dict(zip(columns, row)) for row in rows]
    except sqlite3.Error as e:
        return {"error": str(e), "rows": []}
    await ctx.info(f"db_query returned {len(data)} row(s)")
    return {"path": str(DB_PATH), "row_count": len(data), "columns": columns, "rows": data}


@mcp.tool("execute")
async def db_execute(
    sql: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Execute a write SQL statement: INSERT, UPDATE, DELETE, CREATE, DROP, etc.

    Not for SELECT — use db_query instead.
    """
    if _is_read_only_sql(sql):
        return {
            "error": "Use db_query for SELECT statements.",
        }
    try:
        with _connect() as conn:
            cursor = conn.execute(sql)
            conn.commit()
            rows_affected = cursor.rowcount
            last_row_id = cursor.lastrowid
    except sqlite3.Error as e:
        await ctx.error(f"db_execute failed: {e}")
        write_audit(
            "db",
            "db_execute",
            "error",
            details={"sql_prefix": sql.strip()[:500]},
            error=str(e),
        )
        return {"error": str(e), "rows_affected": -1}
    await ctx.info("db_execute completed")
    write_audit(
        "db",
        "db_execute",
        "ok",
        details={
            "sql_prefix": sql.strip()[:500],
            "rows_affected": rows_affected,
            "last_row_id": last_row_id if last_row_id else None,
        },
    )
    return {
        "path": str(DB_PATH),
        "rows_affected": rows_affected,
        "last_row_id": last_row_id if last_row_id else None,
    }


@mcp.tool("tables")
async def db_tables(
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """List all tables and views in the agent database with row counts."""
    with _connect() as conn:
        cur = conn.execute(
            "SELECT name, type FROM sqlite_master "
            "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' "
            "ORDER BY type, name"
        )
        tables = []
        for row in cur.fetchall():
            name, ttype = row["name"], row["type"]
            try:
                cnt = conn.execute(f'SELECT COUNT(*) AS c FROM "{name}"').fetchone()["c"]
            except sqlite3.Error:
                cnt = None
            tables.append({"name": name, "type": ttype, "approx_rows": cnt})
    await ctx.info(f"Listed {len(tables)} table(s)/view(s)")
    return tables


@mcp.tool("describe")
async def db_describe(
    table: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Show schema and columns for a single table or view."""
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", table):
        return {"error": "Invalid table name."}
    with _connect() as conn:
        cur = conn.execute(f'PRAGMA table_info("{table}")')
        columns = [
            {
                "name": row["name"],
                "type": row["type"],
                "notnull": bool(row["notnull"]),
                "default": row["dflt_value"],
                "pk": bool(row["pk"]),
            }
            for row in cur.fetchall()
        ]
        if not columns:
            return {"error": f"Table or view '{table}' not found."}
    await ctx.info(f"Described table {table}")
    return {"table": table, "path": str(DB_PATH), "columns": columns}
