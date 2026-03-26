import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

from tools.agent_schema import ensure_schema, get_connection
from tools.audit import write_audit
from tools.note_index import (
    delete_note_fts,
    make_summary,
    rebuild_notes_fts_from_disk,
    search_notes_fts,
    upsert_note_fts,
)

mcp = FastMCP("Knowledge Base")

DATA_DIR = Path.home() / ".mcp_agent"
NOTES_DIR = DATA_DIR / "notes"
MEMORY_FILE = DATA_DIR / "memory.json"

NOTES_DIR.mkdir(parents=True, exist_ok=True)


def _note_id(title: str) -> str:
    return hashlib.sha256(title.lower().strip().encode()).hexdigest()[:12]


def _note_path(nid: str) -> Path:
    return NOTES_DIR / f"{nid}.json"


def _load_note(nid: str) -> dict | None:
    path = _note_path(nid)
    if path.exists():
        return json.loads(path.read_text())
    return None


def _save_note_to_disk(note: dict) -> None:
    _note_path(note["id"]).write_text(json.dumps(note, indent=2))


def _all_notes() -> list[dict]:
    notes = []
    for f in NOTES_DIR.glob("*.json"):
        try:
            notes.append(json.loads(f.read_text()))
        except (json.JSONDecodeError, OSError):
            continue
    notes.sort(key=lambda n: n.get("updated_at", ""), reverse=True)
    return notes


def _load_memory() -> dict:
    if MEMORY_FILE.exists():
        try:
            return json.loads(MEMORY_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_memory(mem: dict) -> None:
    MEMORY_FILE.write_text(json.dumps(mem, indent=2))


def _sync_memory_kv(key: str, value: str, saved_at: str) -> None:
    ensure_schema()
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO memory_kv (key, value, saved_at) VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET
                 value = excluded.value,
                 saved_at = excluded.saved_at""",
            (key, value, saved_at),
        )
        conn.commit()


def _delete_memory_kv(key: str) -> None:
    ensure_schema()
    with get_connection() as conn:
        conn.execute("DELETE FROM memory_kv WHERE key = ?", (key,))
        conn.commit()


# ── Notes ────────────────────────────────────────────────────────────────────


@mcp.tool
async def save_note(
    title: str,
    content: str,
    tags: list[str] | None = None,
    ctx: Context = CurrentContext(),
) -> dict:
    """Save a note to the persistent knowledge base.

    Notes are stored on disk at ~/.mcp_agent/notes/ and survive server
    restarts. Use tags to organise by topic.
    """
    try:
        nid = _note_id(title)
        now = datetime.now(timezone.utc).isoformat()
        existing = _load_note(nid)
        summary = make_summary(content)
        note = {
            "id": nid,
            "title": title,
            "content": content,
            "summary": summary,
            "tags": tags or [],
            "created_at": existing["created_at"] if existing else now,
            "updated_at": now,
        }
        _save_note_to_disk(note)
        upsert_note_fts(note)
        await ctx.info(f"Saved note '{title}' ({nid})")
        write_audit(
            "kb",
            "save_note",
            "ok",
            details={"id": nid, "title": title, "tags": tags or []},
        )
        return {"id": nid, "title": title, "saved": True, "path": str(_note_path(nid)), "summary": summary}
    except Exception as e:
        write_audit("kb", "save_note", "error", details={"title": title}, error=str(e))
        raise


@mcp.tool
async def get_note(
    note_id: str,
    ctx: Context = CurrentContext(),
) -> dict | str:
    """Retrieve a single note by its ID."""
    note = _load_note(note_id)
    if not note:
        return f"Note '{note_id}' not found."
    await ctx.info(f"Retrieved note '{note['title']}'")
    return note


@mcp.tool
async def search_notes(
    query: str,
    tag: str | None = None,
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """Search notes using SQLite FTS5 (ranked), with substring fallback."""
    query = (query or "").strip()
    matches: list[dict] = []
    seen: set[str] = set()
    query_lower = query.lower()

    fts_hits = search_notes_fts(query, limit=40) if query else []
    for row in fts_hits:
        nid = row["note_id"]
        note = _load_note(nid)
        if not note:
            continue
        if tag and tag not in note.get("tags", []):
            continue
        note = dict(note)
        note["match_rank"] = row.get("rank")
        matches.append(note)
        seen.add(nid)

    if not matches and query_lower:
        for note in _all_notes():
            if tag and tag not in note.get("tags", []):
                continue
            if query_lower in note["title"].lower() or query_lower in note["content"].lower():
                matches.append(note)

    await ctx.info(f"Search '{query}' matched {len(matches)} note(s)")
    return matches


@mcp.tool
async def list_notes(
    tag: str | None = None,
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """List all notes, optionally filtered by tag. Returns summaries."""
    notes = _all_notes()
    if tag:
        notes = [n for n in notes if tag in n.get("tags", [])]
    out: list[dict] = []
    for n in notes:
        preview = n.get("summary") or make_summary(n.get("content", ""))
        out.append({
            "id": n["id"],
            "title": n["title"],
            "tags": n.get("tags", []),
            "updated_at": n["updated_at"],
            "preview": preview,
        })
    return out


@mcp.tool
async def delete_note(
    note_id: str,
    ctx: Context = CurrentContext(),
) -> str:
    """Delete a note by its ID."""
    path = _note_path(note_id)
    if not path.exists():
        write_audit("kb", "delete_note", "error", details={"note_id": note_id}, error="not found")
        return f"Note '{note_id}' not found."
    try:
        note = json.loads(path.read_text())
        title = note.get("title", note_id)
        path.unlink()
        delete_note_fts(note_id)
        await ctx.info(f"Deleted note '{title}'")
        write_audit("kb", "delete_note", "ok", details={"note_id": note_id, "title": title})
        return f"Deleted '{title}'"
    except Exception as e:
        write_audit("kb", "delete_note", "error", details={"note_id": note_id}, error=str(e))
        raise


@mcp.tool
async def reindex_notes(
    ctx: Context = CurrentContext(),
) -> dict:
    """Rebuild the SQLite FTS index for all JSON notes on disk."""
    try:
        report = rebuild_notes_fts_from_disk()
        await ctx.info("Rebuilt notes FTS index")
        write_audit("kb", "reindex_notes", "ok", details=report)
        return report
    except Exception as e:
        write_audit("kb", "reindex_notes", "error", error=str(e))
        raise


# ── Quick Memory (key-value) ────────────────────────────────────────────────


@mcp.tool
async def remember(
    key: str,
    value: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Store a quick key-value fact in persistent memory.

    Great for remembering preferences, project paths, API endpoints, names,
    or any small piece of information you'll need later.

    Examples:
      remember("editor", "neovim")
      remember("main_project", "/Users/jaden/work/app")
      remember("db_port", "5432")
    """
    try:
        mem = _load_memory()
        saved_at = datetime.now(timezone.utc).isoformat()
        mem[key] = {"value": value, "saved_at": saved_at}
        _save_memory(mem)
        _sync_memory_kv(key, value, saved_at)
        await ctx.info(f"Remembered '{key}'")
        write_audit("kb", "remember", "ok", details={"key": key})
        return {"key": key, "value": value, "saved": True}
    except Exception as e:
        write_audit("kb", "remember", "error", details={"key": key}, error=str(e))
        raise


@mcp.tool
async def recall(
    key: str | None = None,
    ctx: Context = CurrentContext(),
) -> dict | str:
    """Recall a fact from memory by key, or list all stored facts if no key given."""
    mem = _load_memory()
    if key is None:
        if not mem:
            return "Memory is empty."
        return {k: v["value"] for k, v in mem.items()}
    entry = mem.get(key)
    if not entry:
        return f"No memory for '{key}'."
    return {"key": key, "value": entry["value"], "saved_at": entry["saved_at"]}


@mcp.tool
async def forget(
    key: str,
    ctx: Context = CurrentContext(),
) -> str:
    """Remove a fact from memory."""
    mem = _load_memory()
    if key not in mem:
        write_audit("kb", "forget", "error", details={"key": key}, error="not found")
        return f"No memory for '{key}'."
    del mem[key]
    _save_memory(mem)
    _delete_memory_kv(key)
    await ctx.info(f"Forgot '{key}'")
    write_audit("kb", "forget", "ok", details={"key": key})
    return f"Forgot '{key}'"


# ── Resources ────────────────────────────────────────────────────────────────


@mcp.resource("knowledge://stats")
def knowledge_stats() -> dict:
    """Summary statistics about the knowledge base."""
    notes = _all_notes()
    all_tags: set[str] = set()
    for n in notes:
        all_tags.update(n.get("tags", []))
    mem = _load_memory()
    return {
        "total_notes": len(notes),
        "unique_tags": sorted(all_tags),
        "memory_keys": len(mem),
        "storage_path": str(DATA_DIR),
    }
