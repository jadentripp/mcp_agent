"""SQLite FTS5 index for knowledge-base notes (JSON files on disk)."""

import json
import re
import sqlite3
from pathlib import Path

from tools.agent_schema import DATA_DIR, DB_PATH, ensure_schema, get_connection

NOTES_DIR = DATA_DIR / "notes"


def _tags_string(tags: list[str] | None) -> str:
    if not tags:
        return ""
    return " ".join(tags)


def upsert_note_fts(note: dict) -> None:
    ensure_schema()
    nid = note["id"]
    title = note.get("title", "")
    content = note.get("content", "")
    tags = _tags_string(note.get("tags"))
    with get_connection() as conn:
        ensure_schema(conn)
        conn.execute("DELETE FROM notes_fts WHERE note_id = ?", (nid,))
        conn.execute(
            "INSERT INTO notes_fts (note_id, title, content, tags) VALUES (?, ?, ?, ?)",
            (nid, title, content, tags),
        )
        conn.commit()


def delete_note_fts(note_id: str) -> None:
    ensure_schema()
    with get_connection() as conn:
        ensure_schema(conn)
        conn.execute("DELETE FROM notes_fts WHERE note_id = ?", (note_id,))
        conn.commit()


def fts_query_from_user(q: str) -> str:
    """Build an FTS5 MATCH string (AND of quoted tokens / phrases)."""
    q = (q or "").strip()
    if not q:
        return ""
    tokens = re.findall(r'"([^"]+)"|(\S+)', q)
    parts: list[str] = []
    for quoted, word in tokens:
        raw = (quoted or word or "").strip()
        if len(raw) < 2:
            continue
        escaped = raw.replace('"', '""')
        parts.append(f'"{escaped}"')
        if len(parts) >= 12:
            break
    return " AND ".join(parts) if parts else ""


def search_notes_fts(query: str, limit: int = 30) -> list[dict]:
    """FTS5-ranked note ids for MATCH query. Returns [{note_id, rank}]."""
    ensure_schema()
    q = fts_query_from_user(query)
    if not q:
        return []
    with get_connection() as conn:
        ensure_schema(conn)
        try:
            cur = conn.execute(
                """
                SELECT note_id, rank
                FROM notes_fts
                WHERE notes_fts MATCH ?
                ORDER BY rank
                LIMIT ?
                """,
                (q, limit),
            )
            return [{"note_id": row["note_id"], "rank": row["rank"]} for row in cur.fetchall()]
        except sqlite3.OperationalError:
            return []


def rowcount_fts(conn: sqlite3.Connection) -> int:
    r = conn.execute("SELECT COUNT(*) AS c FROM notes_fts").fetchone()
    return int(r["c"]) if r else 0


def rebuild_notes_fts_from_disk() -> dict:
    """Rebuild FTS from all JSON note files."""
    ensure_schema()
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        ensure_schema(conn)
        conn.execute("DELETE FROM notes_fts")
        count = 0
        for f in NOTES_DIR.glob("*.json"):
            try:
                note = json.loads(f.read_text())
                nid = note.get("id")
                if not nid:
                    continue
                conn.execute(
                    "INSERT INTO notes_fts (note_id, title, content, tags) VALUES (?, ?, ?, ?)",
                    (
                        nid,
                        note.get("title", ""),
                        note.get("content", ""),
                        _tags_string(note.get("tags")),
                    ),
                )
                count += 1
            except (json.JSONDecodeError, OSError, sqlite3.Error):
                continue
        conn.commit()
        return {"indexed_notes": count, "db_path": str(DB_PATH)}


def make_summary(content: str, max_chars: int = 220) -> str:
    """Short plain-text summary for list views."""
    text = re.sub(r"\s+", " ", content.strip())
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"
