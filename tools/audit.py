"""Durable audit log for mutating agent actions."""

import json
import re
from datetime import datetime, timezone
from typing import Any

from tools.agent_schema import ensure_schema, get_connection

_SENSITIVE_KEY = re.compile(r"(token|password|secret|api_?key|authorization)", re.I)


def _sanitize_details(obj: Any, max_len: int = 4000) -> str:
    if obj is None:
        return ""
    try:
        if isinstance(obj, dict):
            redacted = {}
            for k, v in obj.items():
                sk = str(k)
                if _SENSITIVE_KEY.search(sk):
                    redacted[sk] = "[redacted]"
                else:
                    redacted[sk] = v
            text = json.dumps(redacted, default=str, ensure_ascii=False)
        else:
            text = json.dumps(obj, default=str, ensure_ascii=False)
    except (TypeError, ValueError):
        text = str(obj)
    if len(text) > max_len:
        text = text[:max_len] + "…"
    return text


def write_audit(
    tool: str,
    action: str,
    status: str,
    details: Any = None,
    error: str | None = None,
) -> None:
    ensure_schema()
    at = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        ensure_schema(conn)
        conn.execute(
            """INSERT INTO audit_log (at, tool, action, status, details_json, error)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                at,
                tool,
                action,
                status,
                _sanitize_details(details) or None,
                (error[:2000] + "…") if error and len(error) > 2000 else error,
            ),
        )
        conn.commit()
