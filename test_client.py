"""Smoke test that exercises every tool namespace."""

import asyncio
import time
from fastmcp import Client


async def main():
    async with Client("http://localhost:8000/mcp") as c:
        tools = await c.list_tools()
        resources = await c.list_resources()
        print(f"Connected — {len(tools)} tools, {len(resources)} resources\n")

        for t in sorted(tools, key=lambda t: t.name):
            print(f"  {t.name}")
        print()

        stamp = str(int(time.time()))
        unique = f"fts_smoke_token_{stamp}"
        note_title = f"Smoke FTS Note {stamp}"

        tests = [
            ("ping", {}),
            ("util_current_datetime", {}),
            ("util_system_info", {}),
            ("util_clipboard_read", {}),
            ("fs_list_directory", {"path": "~"}),
            ("fs_tree", {"path": ".", "max_depth": 2}),
            ("sh_run_command", {"command": "echo hello from MCP"}),
            ("sh_which", {"program": "python3"}),
            ("sys_disk_usage", {}),
            ("sys_memory_usage", {}),
            ("text_analyze_text", {"text": "FastMCP is a framework for building MCP servers and clients."}),
            ("kb_remember", {"key": "test_run", "value": "smoke test passed"}),
            ("kb_recall", {"key": "test_run"}),
            (
                "kb_save_note",
                {
                    "title": note_title,
                    "content": f"This note tests SQLite FTS for keyword {unique}. "
                    "Model Context Protocol connects LLMs to tools.",
                    "tags": ["smoke", "fts"],
                },
            ),
            ("kb_reindex_notes", {}),
            ("kb_search_notes", {"query": unique}),
            ("flow_repo_health_check", {"repo_path": "."}),
            ("flow_project_summary", {"path": ".", "max_depth": 2}),
            (
                "flow_research_topic",
                {"topic": "Model Context Protocol overview", "max_pages": 1},
            ),
            ("web_fetch_page", {"url": "https://example.com"}),
            ("db_tables", {}),
            ("db_query", {"sql": "SELECT tool, action, status FROM audit_log ORDER BY id DESC LIMIT 5"}),
            ("db_execute", {"sql": "CREATE TABLE IF NOT EXISTS smoke(id INTEGER PRIMARY KEY, msg TEXT)"}),
            ("db_query", {"sql": "SELECT COUNT(*) AS c FROM smoke"}),
            ("search_web", {"query": "Model Context Protocol", "max_results": 3}),
        ]

        for name, args in tests:
            try:
                result = await c.call_tool(name, args)
                status = "OK"
                preview = str(result.data)[:120]
            except Exception as e:
                status = "FAIL"
                preview = str(e)[:120]
            print(f"  [{status}] {name}: {preview}")

        # BM25 path: search_tools + call_tool (if present)
        try:
            st = await c.call_tool("search_tools", {"query": "write file disk"})
            print(f"  [OK] search_tools: {str(st.data)[:120]}")
        except Exception as e:
            print(f"  [SKIP/FAIL] search_tools: {e!s:.120}")

        print("\nDone.")


asyncio.run(main())
