"""Conditionally mount external MCP servers (GitHub, Brave, Sequential Thinking)."""

from __future__ import annotations

import logging
import os
import shutil

from fastmcp import FastMCP
from fastmcp.client.transports.stdio import StdioTransport
from fastmcp.server import create_proxy

logger = logging.getLogger(__name__)


def _has_npx() -> bool:
    return shutil.which("npx") is not None


def mount_optional_proxies(mcp: FastMCP) -> None:
    """Mount subprocess/remote proxies when env and tooling are available."""

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get(
        "GITHUB_PERSONAL_ACCESS_TOKEN"
    )
    if token:
        try:
            gh_proxy = create_proxy(
                {
                    "mcpServers": {
                        "default": {
                            "url": "https://api.githubcopilot.com/mcp/",
                            "transport": "http",
                            "headers": {
                                "Authorization": f"Bearer {token}",
                            },
                        }
                    }
                }
            )
            mcp.mount(gh_proxy, namespace="gh")
            logger.info("Mounted GitHub MCP (remote, PAT auth)")
        except Exception:
            logger.exception("Failed to mount GitHub MCP proxy")

    brave_key = os.environ.get("BRAVE_API_KEY")
    if brave_key and _has_npx():
        try:
            brave_proxy = create_proxy(
                StdioTransport(
                    command="npx",
                    args=["-y", "@brave/brave-search-mcp-server", "--transport", "stdio"],
                    env={**os.environ, "BRAVE_API_KEY": brave_key},
                )
            )
            mcp.mount(brave_proxy, namespace="brave")
            logger.info("Mounted Brave Search MCP (stdio)")
        except Exception:
            logger.exception("Failed to mount Brave Search MCP proxy")

    if _has_npx():
        try:
            think_proxy = create_proxy(
                StdioTransport(
                    command="npx",
                    args=["-y", "@modelcontextprotocol/server-sequential-thinking"],
                )
            )
            mcp.mount(think_proxy, namespace="think")
            logger.info("Mounted Sequential Thinking MCP (stdio)")
        except Exception:
            logger.exception("Failed to mount Sequential Thinking MCP proxy")
