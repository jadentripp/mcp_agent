"""High-level composed workflows built from low-level tools."""

from __future__ import annotations

import os
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

from tools.audit import write_audit
from tools.filesystem import read_file, search_files, tree
from tools.git_tools import git_diff, git_log, git_status
from tools.knowledge import save_note
from tools.text_analysis import text_to_markdown_summary
from tools.web_research import fetch_page
from tools.web_search import web_search as duckduckgo_web_search

mcp = FastMCP("Workflow")


def _truncate(text: str, max_chars: int) -> str:
    text = text.strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"


@mcp.tool
async def research_topic(
    topic: str,
    max_pages: int = 3,
    save_note_title: str | None = None,
    tags: list[str] | None = None,
    ctx: Context = CurrentContext(),
) -> dict:
    """Search the web, fetch a few pages, summarize findings, optionally save a note."""
    write_audit(
        "flow",
        "flow_research_topic",
        "started",
        details={"topic": topic, "max_pages": max_pages, "save_note_title": save_note_title},
    )
    errors: list[str] = []
    try:
        max_pages = max(1, min(max_pages, 8))
        await ctx.info(f"Research workflow: {topic[:80]}")
        hits = await duckduckgo_web_search(topic, max_results=max_pages + 5, ctx=ctx)

        fetched: list[dict] = []
        if isinstance(hits, list) and hits and isinstance(hits[0], dict) and hits[0].get("error"):
            errors.append(str(hits[0].get("error")))

        urls = [h.get("url") or h.get("href") for h in hits if isinstance(h, dict)]
        urls = [u for u in urls if u and str(u).startswith("http")][:max_pages]

        combined = ""
        for url in urls:
            try:
                page = await fetch_page(str(url), ctx=ctx)
                if isinstance(page, dict):
                    title = page.get("title") or url
                    text = page.get("text") or page.get("content") or ""
                    chunk = f"## {title}\nSource: {url}\n\n{_truncate(text, 6000)}\n\n"
                    combined += chunk
                    fetched.append({"url": url, "title": title})
            except Exception as e:
                errors.append(f"{url}: {e}")

        if not combined.strip():
            summary = "No page text could be fetched. Check network, URLs, or web_search availability."
        else:
            summary = await text_to_markdown_summary(combined[:50_000], ctx=ctx)

        saved: dict | None = None
        if save_note_title:
            body = f"# Research: {topic}\n\n{summary}\n\n## Sources\n"
            for f in fetched:
                body += f"- {f.get('title')}: {f.get('url')}\n"
            saved = await save_note(save_note_title, body, tags=tags or [], ctx=ctx)

        payload = {
            "topic": topic,
            "hits_count": len(hits) if isinstance(hits, list) else 0,
            "fetched_pages": fetched,
            "summary_markdown": summary,
            "note": saved,
            "errors": errors,
        }
        write_audit(
            "flow",
            "flow_research_topic",
            "ok" if not errors else "partial",
            details={"topic": topic, "pages": len(fetched), "saved": bool(saved)},
        )
        return payload
    except Exception as e:
        write_audit("flow", "flow_research_topic", "error", details={"topic": topic}, error=str(e))
        raise


@mcp.tool
async def repo_health_check(
    repo_path: str | None = None,
    ctx: Context = CurrentContext(),
) -> dict:
    """Compact git health report: branch, status, recent commits, diff summary, risks."""
    write_audit("flow", "flow_repo_health_check", "started", details={"repo_path": repo_path})
    try:
        cwd = (
            str(Path(os.path.expanduser(repo_path or ".")).resolve())
            if repo_path
            else None
        )
        status = await git_status(repo_path=repo_path, ctx=ctx)
        if isinstance(status, dict) and status.get("error"):
            write_audit(
                "flow",
                "flow_repo_health_check",
                "error",
                details={"cwd": status.get("cwd")},
                error=status.get("error"),
            )
            return {"error": status["error"], "cwd": status.get("cwd")}

        commits = await git_log(repo_path=repo_path, count=8, oneline=False, ctx=ctx)
        diff = await git_diff(repo_path=repo_path, staged=False, ctx=ctx)

        risks: list[str] = []
        if isinstance(status, dict):
            if status.get("behind", 0):
                risks.append(f"Behind upstream by {status['behind']} commit(s).")
            if status.get("ahead", 0) and not status.get("upstream"):
                risks.append("Branch has no upstream configured but has local commits.")
            if not status.get("clean"):
                risks.append("Working tree is not clean (staged/unstaged/untracked changes).")
        if isinstance(diff, str) and len(diff) > 12_000:
            risks.append("Large unstaged diff — review before merging or releasing.")

        if isinstance(commits, list):
            commit_summaries = [
                {"hash": c.get("hash", "")[:8], "message": c.get("message", "")}
                for c in commits[:5]
                if isinstance(c, dict)
            ]
        else:
            commit_summaries = [{"raw": str(commits)[:500]}]

        payload = {
            "cwd": (status.get("cwd") if isinstance(status, dict) else cwd),
            "branch": status.get("branch") if isinstance(status, dict) else None,
            "upstream": status.get("upstream") if isinstance(status, dict) else None,
            "ahead": status.get("ahead") if isinstance(status, dict) else None,
            "behind": status.get("behind") if isinstance(status, dict) else None,
            "clean": status.get("clean") if isinstance(status, dict) else None,
            "staged_files": len(status.get("staged", [])) if isinstance(status, dict) else 0,
            "unstaged_files": len(status.get("unstaged", [])) if isinstance(status, dict) else 0,
            "untracked_files": len(status.get("untracked", [])) if isinstance(status, dict) else 0,
            "recent_commits": commit_summaries,
            "diff_excerpt": _truncate(diff, 4000) if isinstance(diff, str) else str(diff),
            "risks": risks,
        }
        write_audit(
            "flow",
            "flow_repo_health_check",
            "ok",
            details={
                "branch": payload.get("branch"),
                "clean": payload.get("clean"),
                "risk_count": len(risks),
            },
        )
        return payload
    except Exception as e:
        write_audit(
            "flow",
            "flow_repo_health_check",
            "error",
            details={"repo_path": repo_path},
            error=str(e),
        )
        raise


@mcp.tool
async def project_summary(
    path: str = ".",
    max_depth: int = 2,
    save_note_title: str | None = None,
    tags: list[str] | None = None,
    ctx: Context = CurrentContext(),
) -> dict:
    """Summarize a folder: tree, key file snippets, optional persisted note."""
    write_audit(
        "flow",
        "flow_project_summary",
        "started",
        details={"path": path, "max_depth": max_depth, "save_note_title": save_note_title},
    )
    try:
        tree_text = await tree(path=path, max_depth=max_depth, show_hidden=False, ctx=ctx)
        combined = f"# Directory tree\n\n{tree_text}\n\n"

        readme_files = await search_files(directory=path, pattern="**/README*", max_results=8, ctx=ctx)
        read_paths: list[str] = []
        for hit in readme_files:
            if isinstance(hit, dict) and hit.get("path"):
                read_paths.append(hit["path"])

        snippets: list[dict] = []
        for fp in read_paths[:3]:
            content = await read_file(fp, max_lines=120, offset=0, ctx=ctx)
            if isinstance(content, dict) and content.get("content"):
                snippets.append({"path": fp, "excerpt": _truncate(content["content"], 2500)})

        cfg_candidates = ["package.json", "pyproject.toml", "Cargo.toml", "go.mod"]
        for name in cfg_candidates:
            hits = await search_files(directory=path, pattern=f"**/{name}", max_results=3, ctx=ctx)
            for hit in hits:
                if not isinstance(hit, dict):
                    continue
                fp = hit.get("path", "")
                if fp.endswith(name) and fp not in read_paths:
                    content = await read_file(fp, max_lines=80, offset=0, ctx=ctx)
                    if isinstance(content, dict) and content.get("content"):
                        snippets.append({"path": fp, "excerpt": _truncate(content["content"], 2000)})
                    read_paths.append(fp)
                    break

        for s in snippets:
            combined += f"## File: {s['path']}\n\n{s['excerpt']}\n\n"

        summary_md = await text_to_markdown_summary(combined[:80_000], ctx=ctx)
        saved = None
        if save_note_title:
            body = f"# Project summary: {path}\n\n{summary_md}\n\n## Tree\n\n```\n{tree_text}\n```\n"
            saved = await save_note(save_note_title, body, tags=tags or ["project"], ctx=ctx)

        payload = {
            "path": path,
            "tree_excerpt": _truncate(tree_text, 6000),
            "snippets": snippets,
            "summary_markdown": summary_md,
            "note": saved,
        }
        write_audit(
            "flow",
            "flow_project_summary",
            "ok",
            details={"path": path, "saved": bool(saved), "snippet_files": len(snippets)},
        )
        return payload
    except Exception as e:
        write_audit(
            "flow",
            "flow_project_summary",
            "error",
            details={"path": path},
            error=str(e),
        )
        raise
