"""
Personal MCP Agent — a composed FastMCP server that gives LLMs full
access to your machine: filesystem, shell, git, web research, system
monitoring, a persistent knowledge base, text analysis, and everyday
utilities. Run it locally and connect from any MCP client.
"""

from fastmcp import FastMCP
from fastmcp.server.transforms.search import BM25SearchTransform

from tools.web_research import mcp as web_research
from tools.web_search import mcp as web_search
from tools.knowledge import mcp as knowledge
from tools.text_analysis import mcp as text_analysis
from tools.utilities import mcp as utilities
from tools.filesystem import mcp as filesystem
from tools.shell import mcp as shell
from tools.git_tools import mcp as git_tools
from tools.system_monitor import mcp as system_monitor
from tools.database import mcp as database
from tools.workflow import mcp as workflow
from tools.optional_proxies import mount_optional_proxies

mcp = FastMCP(
    "Personal Agent",
    instructions=(
        "You are a personal agent running on the user's local machine. "
        "You have filesystem, shell, local git, web fetch, DuckDuckGo web search, "
        "a SQLite database at ~/.mcp_agent/agent.db, system monitoring, a "
        "persistent knowledge base, text analysis, and utilities (clipboard, "
        "encoding, time). Optional remote/subprocess tools may include GitHub "
        "(gh_*), Brave Search (brave_*), and sequential thinking (think_*). "
        "For common jobs prefer high-level workflow tools in the flow_* namespace "
        "(research_topic, repo_health_check, project_summary) before chaining "
        "low-level fs/sh/git/web/kb/db tools. Mutating actions are recorded in "
        "the audit_log table in agent.db (audit-only safety). "
        "Use 'search_tools' to find tools, then 'call_tool' to run them. "
        "'ping' is always visible for health checks."
    ),
    transforms=[BM25SearchTransform(max_results=8, always_visible=["ping"])],
)

mcp.mount(workflow, namespace="flow")
mcp.mount(filesystem, namespace="fs")
mcp.mount(shell, namespace="sh")
mcp.mount(git_tools, namespace="git")
mcp.mount(system_monitor, namespace="sys")
mcp.mount(web_research, namespace="web")
mcp.mount(web_search, namespace="search")
mcp.mount(knowledge, namespace="kb")
mcp.mount(database, namespace="db")
mcp.mount(text_analysis, namespace="text")
mcp.mount(utilities, namespace="util")

mount_optional_proxies(mcp)


@mcp.tool
def ping() -> str:
    """Health check — confirms the Personal Agent is running."""
    return "pong — Personal Agent is running"


if __name__ == "__main__":
    mcp.run(transport="http", port=8000)
