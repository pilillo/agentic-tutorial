"""A small MCP server for lesson 11: the known-issue lookup as an MCP tool, and a prompt.

    uv run python -m flink_lessons.ops_mcp_server      # serves http://127.0.0.1:8765/mcp

Any MCP client can use it: the Flink agent in lesson 11, an IDE, another framework. That is
the point of MCP: the tool is written once, outside the agent, and shared.
"""

from mcp.server.fastmcp import FastMCP

from log_triage import backends

PORT = 8765
server = FastMCP("ops", host="127.0.0.1", port=PORT)


@server.tool()
def lookup_known_issue(service: str, description: str) -> str:
    """Look up known issues for a service.

    Args:
        service: The service that logged the line, e.g. payments-api.
        description: A short description of the problem.
    """
    return backends.lookup_known_issue(service, description)


@server.prompt()
def triage(service: str, message: str) -> str:
    """Ask whether a log line needs a human, checking known issues first."""
    return (
        f"Service {service} logged: {message}\n"
        "Call lookup_known_issue first. Then answer in one sentence: alert or noise, and why."
    )


if __name__ == "__main__":
    server.run("streamable-http")
