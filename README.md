# askmetrics

[![CI](https://github.com/willard/askmetrics/actions/workflows/ci.yml/badge.svg)](https://github.com/willard/askmetrics/actions/workflows/ci.yml)

Analytics agent in Python that answers data questions through safe, tested tools, with an MCP server and scored evals.

> **Status:** early scaffold. The agent, MCP server and evals are not implemented yet.

## Data

Questions run against the Olist Brazilian e-commerce dataset. See [the dataset guide](docs/dataset.md) for a short explanation, table map, starter questions and how to load it into Postgres.

Data: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) (non-commercial use only). This repository does not include the data.

## Development

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest                  # skips Postgres tests
uv run --env-file .env pytest  # runs all tests; see .env.example
uv run ruff check .
uv run ruff format .
```
