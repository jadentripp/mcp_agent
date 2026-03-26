import os
import stat
import fnmatch
from pathlib import Path
from datetime import datetime, timezone

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

from tools.audit import write_audit

mcp = FastMCP("Filesystem")

HOME = Path.home()


def _resolve(path: str) -> Path:
    """Resolve path, expanding ~ and env vars."""
    return Path(os.path.expandvars(os.path.expanduser(path))).resolve()


def _human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def _file_meta(p: Path) -> dict:
    s = p.stat()
    return {
        "name": p.name,
        "path": str(p),
        "size": s.st_size,
        "size_human": _human_size(s.st_size),
        "modified": datetime.fromtimestamp(s.st_mtime, tz=timezone.utc).isoformat(),
        "is_dir": p.is_dir(),
        "is_symlink": p.is_symlink(),
        "permissions": stat.filemode(s.st_mode),
    }


@mcp.tool
async def read_file(
    path: str,
    max_lines: int | None = None,
    offset: int = 0,
    ctx: Context = CurrentContext(),
) -> dict:
    """Read a file and return its contents.

    Supports text files. Use max_lines and offset to read large files
    in chunks (offset is 0-based line number).
    """
    p = _resolve(path)
    if not p.exists():
        return {"error": f"File not found: {p}"}
    if not p.is_file():
        return {"error": f"Not a file: {p}"}

    try:
        text = p.read_text(errors="replace")
    except PermissionError:
        return {"error": f"Permission denied: {p}"}

    lines = text.splitlines(keepends=True)
    total = len(lines)
    if offset:
        lines = lines[offset:]
    if max_lines:
        lines = lines[:max_lines]

    await ctx.info(f"Read {p.name} ({total} lines)")
    return {
        "path": str(p),
        "total_lines": total,
        "offset": offset,
        "lines_returned": len(lines),
        "content": "".join(lines),
    }


@mcp.tool
async def write_file(
    path: str,
    content: str,
    create_dirs: bool = True,
    ctx: Context = CurrentContext(),
) -> dict:
    """Write content to a file, creating parent directories if needed."""
    p = _resolve(path)
    if create_dirs:
        p.parent.mkdir(parents=True, exist_ok=True)
    try:
        p.write_text(content)
    except PermissionError:
        write_audit(
            "fs",
            "write_file",
            "error",
            details={"path": str(p)},
            error="permission denied",
        )
        return {"error": f"Permission denied: {p}"}
    await ctx.info(f"Wrote {len(content)} chars to {p.name}")
    write_audit(
        "fs",
        "write_file",
        "ok",
        details={"path": str(p), "bytes_written": len(content.encode())},
    )
    return {"path": str(p), "bytes_written": len(content.encode())}


@mcp.tool
async def list_directory(
    path: str = ".",
    show_hidden: bool = False,
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """List files and directories at the given path with metadata."""
    p = _resolve(path)
    if not p.is_dir():
        return [{"error": f"Not a directory: {p}"}]

    entries = []
    try:
        for item in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if not show_hidden and item.name.startswith("."):
                continue
            try:
                entries.append(_file_meta(item))
            except (PermissionError, OSError):
                entries.append({"name": item.name, "path": str(item), "error": "access denied"})
    except PermissionError:
        return [{"error": f"Permission denied: {p}"}]

    await ctx.info(f"Listed {len(entries)} items in {p}")
    return entries


@mcp.tool
async def search_files(
    directory: str = ".",
    pattern: str = "*",
    max_results: int = 50,
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """Search for files matching a glob pattern recursively.

    Examples: pattern="*.py", pattern="README*", pattern="**/*.json"
    """
    p = _resolve(directory)
    if not p.is_dir():
        return [{"error": f"Not a directory: {p}"}]

    results = []
    try:
        for match in p.rglob(pattern):
            if len(results) >= max_results:
                break
            if match.name.startswith("."):
                continue
            try:
                results.append(_file_meta(match))
            except (PermissionError, OSError):
                continue
    except PermissionError:
        return [{"error": f"Permission denied: {p}"}]

    await ctx.info(f"Found {len(results)} files matching '{pattern}'")
    return results


@mcp.tool
async def search_in_files(
    directory: str = ".",
    query: str = "",
    extensions: list[str] | None = None,
    max_results: int = 30,
    context_lines: int = 1,
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """Search for text inside files (like grep).

    Searches recursively through text files. Optionally filter by
    file extensions like [".py", ".js", ".md"].
    """
    p = _resolve(directory)
    if not p.is_dir():
        return [{"error": f"Not a directory: {p}"}]

    query_lower = query.lower()
    results = []

    for filepath in p.rglob("*"):
        if len(results) >= max_results:
            break
        if not filepath.is_file() or filepath.name.startswith("."):
            continue
        if extensions and filepath.suffix not in extensions:
            continue
        try:
            if filepath.stat().st_size > 1_000_000:
                continue
            text = filepath.read_text(errors="replace")
        except (PermissionError, OSError, UnicodeDecodeError):
            continue

        lines = text.splitlines()
        for i, line in enumerate(lines):
            if query_lower in line.lower():
                start = max(0, i - context_lines)
                end = min(len(lines), i + context_lines + 1)
                results.append({
                    "file": str(filepath),
                    "line_number": i + 1,
                    "match": line.strip(),
                    "context": "\n".join(lines[start:end]),
                })
                if len(results) >= max_results:
                    break

    await ctx.info(f"Found {len(results)} matches for '{query}'")
    return results


@mcp.tool
async def tree(
    path: str = ".",
    max_depth: int = 3,
    show_hidden: bool = False,
    ctx: Context = CurrentContext(),
) -> str:
    """Show directory tree structure, like the `tree` command."""
    p = _resolve(path)
    if not p.is_dir():
        return f"Not a directory: {p}"

    lines = [str(p)]
    _tree_recurse(p, "", max_depth, show_hidden, lines, 0)
    await ctx.info(f"Tree of {p} ({len(lines)} entries)")
    return "\n".join(lines)


def _tree_recurse(
    directory: Path,
    prefix: str,
    max_depth: int,
    show_hidden: bool,
    lines: list[str],
    depth: int,
):
    if depth >= max_depth:
        return
    try:
        entries = sorted(directory.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
    except PermissionError:
        return

    if not show_hidden:
        entries = [e for e in entries if not e.name.startswith(".")]

    for i, entry in enumerate(entries):
        is_last = i == len(entries) - 1
        connector = "└── " if is_last else "├── "
        suffix = "/" if entry.is_dir() else ""
        lines.append(f"{prefix}{connector}{entry.name}{suffix}")
        if entry.is_dir():
            extension = "    " if is_last else "│   "
            _tree_recurse(entry, prefix + extension, max_depth, show_hidden, lines, depth + 1)


@mcp.tool
async def file_info(
    path: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Get detailed metadata about a file or directory."""
    p = _resolve(path)
    if not p.exists():
        return {"error": f"Path not found: {p}"}
    meta = _file_meta(p)
    if p.is_file():
        meta["extension"] = p.suffix
        meta["lines"] = sum(1 for _ in open(p, errors="replace")) if p.stat().st_size < 10_000_000 else "too large"
    elif p.is_dir():
        try:
            children = list(p.iterdir())
            meta["children"] = len(children)
            meta["child_dirs"] = sum(1 for c in children if c.is_dir())
            meta["child_files"] = sum(1 for c in children if c.is_file())
        except PermissionError:
            meta["children"] = "access denied"
    return meta
