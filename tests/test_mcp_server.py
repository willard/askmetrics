"""Test the MCP server with a real MCP client, connected in memory."""

import contextlib
import json
import os
import sys
import threading

import anyio
import psycopg
import pytest
from mcp import Client, StdioServerParameters

from askmetrics import mcp_server
from askmetrics.tools import DATA_NOTES, FUNCTIONS, TOOLS, run_tool

DATES = {"start": "2018-01-01", "end": "2018-03-31"}

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with Client(mcp_server.server, raise_exceptions=True) as connected:
        yield connected


@pytest.fixture
def connect(monkeypatch):
    """Replace the server's database connection."""

    def use(connection):
        monkeypatch.setenv(mcp_server.db.READER_URL_VAR, "unused")
        monkeypatch.setattr(mcp_server.db, "connect", connection)

    return use


async def test_client_sees_the_agents_tools(client):
    listed = (await client.list_tools()).tools
    assert [
        {"name": tool.name, "description": tool.description, "input_schema": tool.input_schema}
        for tool in listed
    ] == TOOLS
    assert all(tool.annotations.read_only_hint for tool in listed)


async def test_client_is_told_about_the_data(client):
    assert DATA_NOTES in client.instructions


@pytest.mark.parametrize("name", FUNCTIONS)
async def test_every_tool_gives_the_agents_result(client, db, connect, name):
    connect(lambda url: contextlib.nullcontext(db))
    result = await client.call_tool(name, DATES)
    assert not result.is_error
    [content] = result.content
    assert (content.text, False) == run_tool(db, name, DATES)
    assert json.loads(content.text)


@pytest.mark.parametrize(
    ("name", "tool_input", "message"),
    [
        ("run_sql", {"sql": "DROP TABLE orders"}, "no tool named 'run_sql'"),
        ("revenue_by_state", None, "Missing input"),
        ("revenue_by_state", {**DATES, "start": "early 2018"}, "Invalid input"),
        ("top_products", {**DATES, "limit": 1000}, "from 1 to 100"),
    ],
    ids=["unknown tool", "no input", "bad date", "limit too high"],
)
async def test_mistakes_are_explained_to_the_model(client, connect, name, tool_input, message):
    connect(lambda url: contextlib.nullcontext())
    result = await client.call_tool(name, tool_input)
    assert result.is_error
    assert message in result.content[0].text


async def test_database_failure_does_not_leak_details(client, connect, capsys):
    def fail(url):
        raise psycopg.OperationalError("cannot reach secret-host")

    connect(fail)
    result = await client.call_tool("revenue_by_state", DATES)
    assert result.is_error
    assert "not available" in result.content[0].text
    assert "secret-host" not in result.content[0].text
    output = capsys.readouterr()
    assert "secret-host" in output.err
    assert output.out == ""  # stdout belongs to the protocol


async def test_spaces_around_the_database_url_are_ignored(client, connect, monkeypatch):
    urls = []

    def record(url):
        urls.append(url)
        return contextlib.nullcontext()

    connect(record)
    monkeypatch.setenv(mcp_server.db.READER_URL_VAR, " postgresql://localhost/none\n")
    await client.call_tool("run_sql", {})
    assert urls == ["postgresql://localhost/none"]


async def test_calls_can_overlap(client, connect, monkeypatch):
    connect(lambda url: contextlib.nullcontext())
    barrier = threading.Barrier(2, timeout=5)  # opens only if both calls run at once

    def wait_for_the_other_call(*_):
        barrier.wait()
        return "[]", False

    monkeypatch.setattr(mcp_server, "run_tool", wait_for_the_other_call)
    async with anyio.create_task_group() as group:
        for _ in range(2):
            group.start_soon(client.call_tool, "revenue_by_state", DATES)


async def test_command_speaks_mcp_over_stdio():
    command = StdioServerParameters(
        command=sys.executable,
        args=["-m", "askmetrics.mcp_server"],
        env={**os.environ, mcp_server.db.READER_URL_VAR: "postgresql://127.0.0.1:1/none"},
    )
    async with Client(command) as client:
        assert len((await client.list_tools()).tools) == len(TOOLS)
        assert (await client.call_tool("revenue_by_state", DATES)).is_error


@pytest.mark.parametrize("url", ["", "  "])
def test_blank_database_url_is_explained(monkeypatch, url):
    monkeypatch.setenv(mcp_server.db.READER_URL_VAR, url)
    with pytest.raises(SystemExit, match=f"Set {mcp_server.db.READER_URL_VAR}"):
        mcp_server.main()
