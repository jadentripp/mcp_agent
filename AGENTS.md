## Learned User Preferences

- Orient MCP work toward a genuinely useful personal agent, not a one-off demo.
- When many tools exist, prioritize discoverability (for example, a tool search or similar affordance).
- Prefer scaling capability by composing additional MCP servers rather than cramming everything into one surface.
- When implementing from an attached plan, do not edit the plan file; use the existing todos, mark items in progress in order, and complete all of them.
- Brief confirmations (for example, agreeing to expand or go to the “next level”) are sufficient to proceed with larger changes.

## Learned Workspace Facts

- The workspace is a Python FastMCP project: a composed MCP server that mounts namespaced sub-servers for web research, knowledge notes, text analysis, and utilities.
- The server is typically run over HTTP on port 8000 (for example `python server.py` or the FastMCP CLI with `--transport http --port 8000`).
- Core dependencies are declared in `requirements.txt` (notably FastMCP and HTTP client libraries such as httpx).
- Web-fetch tooling may use relaxed TLS verification in local development to avoid common macOS/Python certificate-store issues.
