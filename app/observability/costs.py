# app/observability/costs.py
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

COSTS: dict[str, dict[str, float]] = {
    # price per million tokens
    "claude-haiku-4-5": {"input": 1.00, "output": 5.00},
    "claude-sonnet-4-5": {"input": 3.00, "output": 15.00},
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
}

LOG_PATH = Path("logs/events.jsonl")


def compute_cost(model: str, tokens_in: int, tokens_out: int) -> float:
    rates = COSTS.get(model)
    if rates is None:
        logger.warning(f"Unknown model '{model}', cost tracking skipped.")
        return 0.0

    cost = (tokens_in * rates["input"] + tokens_out * rates["output"]) / 1_000_000

    _log_event({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": round(cost, 6),
    })

    return cost


def _log_event(event: dict) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a") as f:
            f.write(json.dumps(event) + "\n")
    except OSError as e:
        logger.error(f"Failed to write cost log: {e}")