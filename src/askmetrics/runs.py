"""The record of one question, and the log file that keeps every record."""

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

DEFAULT_LOG = Path("logs/runs.jsonl")


@dataclass(frozen=True)
class ToolRun:
    name: str
    input: dict[str, Any]
    error: str | None = None


@dataclass
class Run:
    question: str
    model: str
    started_at: datetime
    outcome: Literal["answered", "cannot_answer", "error"] = "error"
    answer: str | None = None
    error: str | None = None
    # What failed. "agent" means the connections worked, but the model gave no usable answer.
    error_kind: Literal["agent", "model", "database"] | None = None
    tool_calls: list[ToolRun] = field(default_factory=list)
    steps: int = 0  # replies from the model
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal | None = Decimal(0)  # an estimate; None if a price is not known
    seconds: float = 0.0


def append(run: Run, path: Path = DEFAULT_LOG) -> None:
    """Add the run to the log as one line of JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(asdict(run), default=str, ensure_ascii=False)
    with path.open("a", encoding="utf-8") as file:
        file.write(line + "\n")
