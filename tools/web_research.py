import re
import urllib.parse
from html.parser import HTMLParser

import httpx
from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

mcp = FastMCP("Web Research")


class _TextExtractor(HTMLParser):
    """Strips HTML tags and extracts visible text."""

    def __init__(self):
        super().__init__()
        self._pieces: list[str] = []
        self._skip_depth = 0
        self._SKIP_TAGS = frozenset({"script", "style", "noscript", "svg", "head"})

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag):
        if tag in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)

    def handle_data(self, data):
        if self._skip_depth == 0:
            text = data.strip()
            if text:
                self._pieces.append(text)

    def get_text(self) -> str:
        return "\n".join(self._pieces)


class _LinkExtractor(HTMLParser):
    """Extracts all anchor hrefs from HTML."""

    def __init__(self, base_url: str):
        super().__init__()
        self.links: list[dict[str, str]] = []
        self._base = base_url

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attr_dict = dict(attrs)
            href = attr_dict.get("href", "")
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                absolute = urllib.parse.urljoin(self._base, href)
                text = attr_dict.get("title", "")
                self.links.append({"url": absolute, "text": text})


def _http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(follow_redirects=True, timeout=15, verify=False)


@mcp.tool
async def fetch_page(
    url: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Fetch a web page and return its text content, title, and metadata.

    Strips HTML to plain text so LLMs can digest the content directly.
    """
    await ctx.info(f"Fetching {url}")
    async with _http_client() as client:
        resp = await client.get(url, headers={"User-Agent": "FastMCP-Research-Agent/1.0"})
        resp.raise_for_status()

    html = resp.text
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.DOTALL | re.IGNORECASE)
    title = title_match.group(1).strip() if title_match else ""

    extractor = _TextExtractor()
    extractor.feed(html)
    body = extractor.get_text()
    truncated = len(body) > 12_000
    body = body[:12_000]

    return {
        "url": str(resp.url),
        "status": resp.status_code,
        "title": title,
        "content_length": len(body),
        "truncated": truncated,
        "text": body,
    }


@mcp.tool
async def extract_links(
    url: str,
    ctx: Context = CurrentContext(),
) -> list[dict[str, str]]:
    """Extract all hyperlinks from a web page.

    Returns a list of {url, text} dicts for every anchor tag found.
    """
    await ctx.info(f"Extracting links from {url}")
    async with _http_client() as client:
        resp = await client.get(url, headers={"User-Agent": "FastMCP-Research-Agent/1.0"})
        resp.raise_for_status()

    parser = _LinkExtractor(str(resp.url))
    parser.feed(resp.text)
    await ctx.info(f"Found {len(parser.links)} links")
    return parser.links


@mcp.tool
async def multi_fetch(
    urls: list[str],
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """Fetch multiple URLs concurrently and return their text content.

    Useful for comparing information across sources. Limited to 5 URLs at a time.
    """
    urls = urls[:5]
    await ctx.report_progress(0, len(urls))
    results = []

    async with _http_client() as client:
        for i, url in enumerate(urls):
            try:
                resp = await client.get(
                    url, headers={"User-Agent": "FastMCP-Research-Agent/1.0"}
                )
                resp.raise_for_status()
                extractor = _TextExtractor()
                extractor.feed(resp.text)
                body = extractor.get_text()[:6_000]
                results.append({"url": url, "status": resp.status_code, "text": body})
            except Exception as e:
                results.append({"url": url, "error": str(e)})
            await ctx.report_progress(i + 1, len(urls))

    return results


@mcp.resource("research://user-agent")
def user_agent_info() -> str:
    """The User-Agent string this research agent uses."""
    return "FastMCP-Research-Agent/1.0"
