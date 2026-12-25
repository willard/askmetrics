# askmetrics

[![CI](https://github.com/willard/askmetrics/actions/workflows/ci.yml/badge.svg)](https://github.com/willard/askmetrics/actions/workflows/ci.yml)

Analytics agent in Python that answers data questions through safe, tested tools, with an MCP server and scored evals.

> **Status:** early scaffold. The agent, MCP server and evals are not implemented yet.

## Development

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format .
```
