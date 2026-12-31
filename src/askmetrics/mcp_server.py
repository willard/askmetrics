"""The same tools for other AI apps, over the Model Context Protocol (MCP).

This file only translates. Names, descriptions and input rules come from tools.TOOLS, and calls go
through tools.run_tool(), so the agent and the server cannot drift apart.
"""

import os
import sys
from importlib.metadata import version

import anyio
import psycopg
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)

from askmetrics import db
from askmetrics.tools import DATA_NOTES, TOOLS, run_tool

INSTRUCTIONS = f"""\
Answers business questions about Olist, a Brazilian online marketplace.

{DATA_NOTES}\
"""

# The hints tell the app that calls change nothing and stay inside this one database.
HINTS = ToolAnnotations(read_only_hint=True, open_world_hint=False)


async def list_tools(
    ctx: ServerRequestContext, params: PaginatedRequestParams | None
) -> ListToolsResult:
    return ListToolsResult(tools=[Tool(**tool, annotations=HINTS) for tool in TOOLS])


async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
    # A query blocks, so it runs in a thread to keep the server responsive.
    content, is_error = await anyio.to_thread.run_sync(_run, params.name, params.arguments or {})
    return CallToolResult(content=[TextContent(type="text", text=content)], is_error=is_error)


def _run(name: str, tool_input: dict) -> tuple[str, bool]:
    try:
        # One connection per call: calls can overlap, and the server outlives database restarts.
        with db.connect(os.environ[db.READER_URL_VAR].strip()) as conn:
            return run_tool(conn, name, tool_input)
    except (PermissionError, psycopg.Error) as error:
        # The details can include the database address, so they go to the server's log only.
        print(f"The database failed: {error}", file=sys.stderr)
        return "The database is not available. Trying other inputs will not help.", True


server = Server(
    "askmetrics",
    version=version("askmetrics"),
    instructions=INSTRUCTIONS,
    on_list_tools=list_tools,
    on_call_tool=call_tool,
)


async def _serve() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main() -> None:
    """Command line entry point: an AI app starts this and talks to it over stdin and stdout."""
    if not os.environ.get(db.READER_URL_VAR, "").strip():
        sys.exit(f"Set {db.READER_URL_VAR}. See .env.example.")
    anyio.run(_serve)


if __name__ == "__main__":
    main()
