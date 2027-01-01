# askmetrics

[![CI](https://github.com/willard/askmetrics/actions/workflows/ci.yml/badge.svg)](https://github.com/willard/askmetrics/actions/workflows/ci.yml)

Analytics agent in Python that answers data questions through safe, tested tools, with an MCP server and scored evals.

> **Status:** early scaffold. The agent, the MCP server and the scored evals work.

## Data

Questions run against the Olist Brazilian e-commerce dataset. See [the dataset guide](docs/dataset.md) for a short explanation, table map, starter questions and how to load it into Postgres.

Data: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) (non-commercial use only). This repository does not include the data.

## Metric functions

[`askmetrics.metrics`](src/askmetrics/metrics.py) has typed, read-only functions that answer common questions. Every input is checked, and values reach the database only as query parameters. See [why the agent uses tools and never writes SQL](docs/why-tools.md).

They connect as a separate database user that can read the Olist tables and cannot change them. A query stops after 10 seconds, and a result over 1,000 rows is an error. After [loading the data](docs/dataset.md#getting-the-data), create the user once:

```bash
uv run --env-file .env askmetrics-create-reader
```

| Function | Returns |
|---|---|
| `revenue_by_period` | Revenue, orders and average order value by day, week, month, quarter or year |
| `top_products` | Best-selling products by revenue or units |
| `top_categories` | Best-selling categories by revenue or units |
| `revenue_by_state` | Revenue, orders and customers by state |
| `late_deliveries_by_period` | Share of orders that arrived late |
| `review_scores_by_delivery` | Review scores for late and on-time orders |

```python
import os
from datetime import date

from askmetrics import db, metrics

with db.connect(os.environ["ASKMETRICS_READER_DATABASE_URL"]) as conn:
    for row in metrics.revenue_by_period(conn, date(2018, 1, 1), date(2018, 6, 30)):
        print(row.period_start, row.revenue)
```

## Agent

[`askmetrics.agent`](src/askmetrics/agent.py) answers questions in plain language. It is a hand-written loop: the model names a tool, the code runs it and sends back the result, and this repeats until the model answers. [`askmetrics.tools`](src/askmetrics/tools.py) describes the metric functions to the model.

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
uv run --env-file .env askmetrics-ask "How much did we grow in the first half of 2018?"
```

Each question makes paid calls to the Claude API and sends it the question and the tool results. The database itself stays local.

If no tool fits, the answer starts with "I can't answer that" and says what is missing. It also starts that way if the Claude API declines a request for safety reasons. The agent stops after 10 steps, where a step is one reply from the model.

Every run is added to `logs/runs.jsonl` in the current folder, which git ignores: question, outcome, answer, tool calls, tokens, estimated cost and time. Runs that fail or are stopped with Ctrl-C are logged too.

The loop does not depend on Claude. It uses the small interface in [`askmetrics.model`](src/askmetrics/model.py), and [`askmetrics.claude`](src/askmetrics/claude.py) is the only file that knows the Claude API. To swap the provider, write another class with a `name` and a `reply()` method.

## Evals

One command asks the agent [50 questions](evals/questions.toml) and scores the answers with plain code. It makes paid calls to the Claude API.

```bash
uv run --env-file .env askmetrics-eval
```

The first run scored [48 of 50](evals/README.md#baseline) with Claude Opus 5.6, or 49 after one expectation that was too strict was changed. The questions include vague ones, ones the data cannot answer and prompt injection. See [how the score works](evals/README.md).

## MCP server

[`askmetrics.mcp_server`](src/askmetrics/mcp_server.py) gives the same tools to other AI apps through the [Model Context Protocol](https://modelcontextprotocol.io/). It only translates: the names, descriptions, checks and queries are the ones the agent uses.

![Claude Code answers a question about product categories with the askmetrics tools](docs/mcp-demo.gif)

To add it to Claude Code, run this in the repository folder, after creating the read-only user:

```bash
claude mcp add askmetrics -- uv run --directory "$PWD" --env-file "$PWD/.env" askmetrics-mcp
```

Other apps need the same command, with full paths, in their MCP settings. The app starts the server itself. Tool results go to that app and its model provider.

To look at the tools and try them by hand, use [MCP Inspector](https://github.com/modelcontextprotocol/inspector):

```bash
npx @modelcontextprotocol/inspector uv run --env-file .env askmetrics-mcp
```

The server uses version 2.4.1 of the [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/v2/), pinned in `pyproject.toml`. Its tests connect a real MCP client in memory.

## Development

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest                  # skips tests that need Postgres
uv run --env-file .env pytest  # runs all tests; needs the loaded data and read-only user
uv run ruff check .
uv run ruff format .
```
