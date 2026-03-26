"""Shared SQLite schema for ~/.mcp_agent/agent.db (audit, FTS notes, optional KV)."""

import sqlite3
from pathlib import Path

DATA_DIR = Path.home() / ".mcp_agent"
DB_PATH = DATA_DIR / "agent.db"


def get_connection() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_schema(conn: sqlite3.Connection | None = None) -> None:
    """Create tables/indexes if missing. Idempotent."""
    own = conn is None
    if own:
        conn = get_connection()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                at TEXT NOT NULL,
                tool TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                details_json TEXT,
                error TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_audit_at ON audit_log(at);
            CREATE INDEX IF NOT EXISTS idx_audit_tool ON audit_log(tool);

            CREATE TABLE IF NOT EXISTS memory_kv (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                saved_at TEXT NOT NULL
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                note_id UNINDEXED,
                title,
                content,
                tags,
                tokenize = 'porter unicode61'
            );
            """
        )
        conn.commit()
    finally:
        if own:
            conn.close()
