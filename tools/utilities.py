import hashlib
import base64
import json
import platform
import subprocess
import os
import uuid as _uuid
from datetime import datetime, timezone

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

from tools.audit import write_audit

mcp = FastMCP("Utilities")


# ── Date & Time ──────────────────────────────────────────────────────────────


@mcp.tool
async def current_datetime(
    ctx: Context = CurrentContext(),
) -> dict:
    """Get the current date and time in multiple formats."""
    now = datetime.now(timezone.utc)
    return {
        "iso": now.isoformat(),
        "unix": int(now.timestamp()),
        "human": now.strftime("%A, %B %d, %Y at %I:%M %p UTC"),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
    }


@mcp.tool
async def epoch_converter(
    value: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Convert between epoch timestamps and ISO date strings."""
    try:
        epoch = int(value)
        dt = datetime.fromtimestamp(epoch, tz=timezone.utc)
        return {"input": value, "type": "epoch", "iso": dt.isoformat(), "human": dt.strftime("%Y-%m-%d %H:%M:%S UTC")}
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return {"input": value, "type": "iso", "epoch": int(dt.timestamp()), "human": dt.strftime("%Y-%m-%d %H:%M:%S UTC")}
    except ValueError:
        return {"input": value, "error": "Could not parse as epoch or ISO date."}


# ── Hashing & Encoding ──────────────────────────────────────────────────────


@mcp.tool
async def hash_text(
    text: str,
    algorithm: str = "sha256",
    ctx: Context = CurrentContext(),
) -> dict:
    """Hash text using md5, sha1, sha256, or sha512."""
    algos = {"md5": hashlib.md5, "sha1": hashlib.sha1, "sha256": hashlib.sha256, "sha512": hashlib.sha512}
    if algorithm not in algos:
        return {"error": f"Unsupported algorithm. Use one of: {list(algos.keys())}"}
    digest = algos[algorithm](text.encode()).hexdigest()
    return {"algorithm": algorithm, "hash": digest, "input_length": len(text)}


@mcp.tool
async def encode_decode(
    text: str,
    operation: str = "base64_encode",
    ctx: Context = CurrentContext(),
) -> dict:
    """Encode or decode text. Operations: base64_encode, base64_decode,
    url_encode, url_decode.
    """
    import urllib.parse

    ops = {
        "base64_encode": lambda t: base64.b64encode(t.encode()).decode(),
        "base64_decode": lambda t: base64.b64decode(t.encode()).decode(),
        "url_encode": lambda t: urllib.parse.quote(t),
        "url_decode": lambda t: urllib.parse.unquote(t),
    }
    if operation not in ops:
        return {"error": f"Unsupported. Use one of: {list(ops.keys())}"}
    try:
        return {"operation": operation, "input": text, "output": ops[operation](text)}
    except Exception as e:
        return {"operation": operation, "error": str(e)}


# ── JSON & Data ──────────────────────────────────────────────────────────────


@mcp.tool
async def generate_uuid(
    count: int = 1,
    ctx: Context = CurrentContext(),
) -> list[str]:
    """Generate one or more UUIDv4 strings."""
    return [str(_uuid.uuid4()) for _ in range(min(count, 20))]


@mcp.tool
async def json_format(
    raw_json: str,
    indent: int = 2,
    ctx: Context = CurrentContext(),
) -> str:
    """Pretty-print a JSON string."""
    try:
        return json.dumps(json.loads(raw_json), indent=indent, ensure_ascii=False)
    except json.JSONDecodeError as e:
        return f"Invalid JSON: {e}"


@mcp.tool
async def json_query(
    raw_json: str,
    path: str,
    ctx: Context = CurrentContext(),
) -> str:
    """Extract a value from JSON using a dot-separated path.

    Example: path="data.users.0.name" extracts data["users"][0]["name"]
    """
    try:
        obj = json.loads(raw_json)
    except json.JSONDecodeError as e:
        return f"Invalid JSON: {e}"

    parts = path.split(".")
    current = obj
    for part in parts:
        try:
            idx = int(part)
            current = current[idx]
        except (ValueError, TypeError):
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return f"Cannot traverse '{part}' in {type(current).__name__}"
        if current is None:
            return "null"
    return json.dumps(current, indent=2) if isinstance(current, (dict, list)) else str(current)


# ── Clipboard ────────────────────────────────────────────────────────────────


@mcp.tool
async def clipboard_read(
    ctx: Context = CurrentContext(),
) -> str:
    """Read the current contents of the system clipboard."""
    if platform.system() == "Darwin":
        result = subprocess.run(["pbpaste"], capture_output=True, text=True)
        return result.stdout
    elif platform.system() == "Linux":
        result = subprocess.run(["xclip", "-selection", "clipboard", "-o"], capture_output=True, text=True)
        return result.stdout
    return "Clipboard not supported on this OS."


@mcp.tool
async def clipboard_write(
    text: str,
    ctx: Context = CurrentContext(),
) -> str:
    """Write text to the system clipboard."""
    if platform.system() == "Darwin":
        subprocess.run(["pbcopy"], input=text, text=True)
        await ctx.info(f"Copied {len(text)} chars to clipboard")
        write_audit("util", "clipboard_write", "ok", details={"chars": len(text)})
        return f"Copied {len(text)} characters to clipboard."
    elif platform.system() == "Linux":
        subprocess.run(["xclip", "-selection", "clipboard"], input=text, text=True)
        write_audit("util", "clipboard_write", "ok", details={"chars": len(text)})
        return f"Copied {len(text)} characters to clipboard."
    write_audit("util", "clipboard_write", "error", error="unsupported OS")
    return "Clipboard not supported on this OS."


# ── System ───────────────────────────────────────────────────────────────────


@mcp.tool
async def system_info(
    ctx: Context = CurrentContext(),
) -> dict:
    """Get basic system information."""
    return {
        "os": platform.system(),
        "os_version": platform.mac_ver()[0] or platform.version(),
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "hostname": platform.node(),
        "cpu_count": os.cpu_count(),
        "home": str(os.path.expanduser("~")),
        "user": os.environ.get("USER", os.environ.get("USERNAME", "unknown")),
    }


@mcp.tool
async def open_url(
    url: str,
    ctx: Context = CurrentContext(),
) -> str:
    """Open a URL in the default browser."""
    import webbrowser

    webbrowser.open(url)
    await ctx.info(f"Opened {url}")
    write_audit("util", "open_url", "ok", details={"url": url[:2000]})
    return f"Opened {url} in default browser."


@mcp.tool
async def open_path(
    path: str,
    ctx: Context = CurrentContext(),
) -> str:
    """Open a file or directory in Finder / file manager."""
    resolved = os.path.expanduser(path)
    if platform.system() == "Darwin":
        subprocess.Popen(["open", resolved])
    elif platform.system() == "Linux":
        subprocess.Popen(["xdg-open", resolved])
    else:
        subprocess.Popen(["explorer", resolved])
    await ctx.info(f"Opened {resolved}")
    write_audit("util", "open_path", "ok", details={"path": resolved[:2000]})
    return f"Opened {resolved}"


@mcp.resource("system://info")
def sys_info_resource() -> dict:
    """System information resource."""
    return {
        "os": platform.system(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "user": os.environ.get("USER", "unknown"),
    }
