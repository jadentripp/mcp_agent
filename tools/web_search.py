"""Web search via DuckDuckGo (no API key). Complements web_fetch and Brave MCP."""

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

mcp = FastMCP("Web Search")


@mcp.tool("web")
async def web_search(
    query: str,
    max_results: int = 10,
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """Search the web with DuckDuckGo. Returns titles, URLs, and text snippets.

    Use this to discover pages; follow up with web_fetch_page for full content.
    """
    max_results = max(1, min(max_results, 25))
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        return [{"error": "duckduckgo_search package not installed"}]

    await ctx.info(f"DuckDuckGo search: {query[:80]}")
    with DDGS() as ddgs:
        hits = list(ddgs.text(query, max_results=max_results))

    return [
        {
            "title": h.get("title", ""),
            "url": h.get("href", ""),
            "snippet": h.get("body", ""),
        }
        for h in hits
    ]


@mcp.tool("news")
async def web_news(
    query: str,
    max_results: int = 10,
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """Search recent news via DuckDuckGo."""
    max_results = max(1, min(max_results, 25))
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        return [{"error": "duckduckgo_search package not installed"}]

    await ctx.info(f"DuckDuckGo news: {query[:80]}")
    with DDGS() as ddgs:
        hits = list(ddgs.news(query, max_results=max_results))

    return [
        {
            "title": h.get("title", ""),
            "url": h.get("url", ""),
            "source": h.get("source", ""),
            "date": h.get("date", ""),
        }
        for h in hits
    ]
