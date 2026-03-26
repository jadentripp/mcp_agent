# Personal MCP Agent

A powerful personal agent built with FastMCP that gives any LLM deep access
to your local machine — filesystem, shell, git, web fetch and web search,
SQLite, system monitoring, a persistent knowledge base, and everyday
utilities. Optional **GitHub**, **Brave Search**, and **Sequential Thinking**
MCP servers mount automatically when configured.

Tool discovery uses **BM25 search**: the client typically only sees `ping`,
`search_tools`, and `call_tool`, so a large catalog stays token-efficient.

## Quick Start

```bash
pip install -r requirements.txt

# Optional: GitHub API (remote MCP)
export GITHUB_TOKEN=ghp_...   # or GITHUB_PERSONAL_ACCESS_TOKEN

# Optional: Brave Search (richer than DuckDuckGo)
export BRAVE_API_KEY=...

# Run over HTTP (http://localhost:8000/mcp)
python server.py

# Or use the FastMCP CLI
fastmcp run server.py:mcp --transport http --port 8000
```

**Requires `npx`** (Node.js) for Sequential Thinking and Brave Search stdio servers.

## What It Can Do

### Workflows (`flow_*`) — 3 tools
High-level composed flows over low-level tools. Prefer these for common asks:
- **`flow_research_topic`** — web search + fetch + markdown summary; optional `kb_save_note`.
- **`flow_repo_health_check`** — git status, recent commits, diff excerpt, risk hints.
- **`flow_project_summary`** — directory tree, README/manifest snippets, summary; optional note.

### Filesystem (`fs_*`) — 7 tools
Read/write files, list directories, search by name or content, directory trees,
file metadata.

### Shell (`sh_*`) — 4 tools
### Git (`git_*`) — 5 tools
### System Monitor (`sys_*`) — 6 tools

### Web — `web_*` + `search_*`
- **web_*** — fetch pages, extract links, multi-fetch (plain HTTP).
- **search_*** — DuckDuckGo **search_web** and **search_news** (no API key).

### Database (`db_*`) — 4 tools
Personal SQLite at `~/.mcp_agent/agent.db`: **`db_query`** (SELECT only),
**`db_execute`** (writes), **`db_tables`**, **`db_describe`**.

Shared schema (created automatically) also includes:
- **`audit_log`** — one row per instrumented mutating action (`tool`, `action`, `status`, `details_json`, `error`, `at`).
- **`notes_fts`** — FTS5 virtual table mirroring note titles, bodies, and tags (see Knowledge Base).
- **`memory_kv`** — optional mirror of `remember` / `forget` keys for future unified search.

### Knowledge Base (`kb_*`) — 9 tools
Notes under `~/.mcp_agent/notes/` (JSON). **`kb_search_notes`** queries the **FTS5** index first (ranked), with substring fallback. **`kb_list_notes`** uses a stored/generated **`summary`** preview. **`kb_reindex_notes`** rebuilds FTS from all JSON files on disk. Quick memory: `remember` / `recall` / `forget`.

### Text (`text_*`) — 5 | Utilities (`util_*`) — 10

### Optional proxies (namespaced when mounted)

| Namespace | Condition | Source |
|-----------|-----------|--------|
| `gh_*` | `GITHUB_TOKEN` or `GITHUB_PERSONAL_ACCESS_TOKEN` | `https://api.githubcopilot.com/mcp/` |
| `brave_*` | `BRAVE_API_KEY` + `npx` | `@brave/brave-search-mcp-server` |
| `think_*` | `npx` | `@modelcontextprotocol/server-sequential-thinking` |

## Data on disk

```
~/.mcp_agent/
├── agent.db        ← SQLite (queries, audit_log, notes_fts FTS5, memory_kv)
├── notes/          ← Note JSON files (source of truth for note text)
└── memory.json     ← Key-value memory
```

## Architecture

```
server.py
tools/
├── optional_proxies.py   ← conditional GitHub / Brave / Sequential Thinking
├── agent_schema.py       ← shared DB path + DDL (audit, FTS, memory_kv)
├── audit.py              ← write_audit helper
├── note_index.py         ← FTS upsert/search/rebuild + make_summary
├── workflow.py           ← flow_* composed workflows
├── database.py           ← db_*
├── web_search.py         ← search_*
├── filesystem.py, shell.py, git_tools.py, system_monitor.py
├── web_research.py, knowledge.py, text_analysis.py, utilities.py
```

## Connect From a Client

```python
import asyncio
from fastmcp import Client

async def main():
    async with Client("http://localhost:8000/mcp") as c:
        r = await c.call_tool("search_tools", {"query": "run sql select"})
        print(r)

asyncio.run(main())
```

## Use From Codex CLI

This repo includes a committed project-scoped Codex MCP config at `.codex/config.toml`.
Once Codex treats this repo as a trusted project, it can launch the Personal Agent
directly over stdio with no separate HTTP server process.

Prerequisites:
- Install dependencies: `pip install -r requirements.txt`
- Ensure `fastmcp` is on your `PATH`
- Optional env vars are forwarded through Codex for proxy tools:
  `GITHUB_TOKEN`, `GITHUB_PERSONAL_ACCESS_TOKEN`, `BRAVE_API_KEY`

Trust requirement:
- Codex only loads project-scoped `.codex/config.toml` files for trusted projects.
- If this repo is not trusted yet, add a user-level trust entry in `~/.codex/config.toml`:

```toml
[projects."/absolute/path/to/mcp_agent"]
trust_level = "trusted"
```

Verification:
- Run `codex mcp list` inside this repo and confirm `personal_agent` appears
- In the Codex TUI, run `/mcp` and confirm the same server is available
- A simple non-interactive smoke test looks like:

```bash
codex exec --color never --full-auto \
  -c 'projects={"/absolute/path/to/mcp_agent"={trust_level="trusted"}}' \
  'Use the personal_agent MCP server. Call its ping tool and return only the ping string.'
```

Expected result:

```text
pong — Personal Agent is running
```

Notes:
- Codex uses the committed stdio MCP config; it does not need the separate experimental
  Codex app-server protocol for this repo.
- The existing HTTP flow (`python server.py` or `fastmcp run server.py:mcp --transport http --port 8000`)
  still works for manual testing and other MCP clients.

## Install Into Cursor / Claude Desktop

```bash
fastmcp install server.py:mcp --name "Personal Agent"
```
