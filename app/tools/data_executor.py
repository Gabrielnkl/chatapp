# app/tools/data_executor.py
import logging

from app.tools.code_sandbox import SandboxResult, run_code

logger = logging.getLogger(__name__)

# ── Pandas preamble ───────────────────────────────────────────────────────────

PANDAS_PREAMBLE = """\
import pandas as pd
import numpy as np
import json
from io import StringIO
"""


# ── Result parsing ────────────────────────────────────────────────────────────

def _parse_output(stdout: str) -> tuple[any, str]:
    """
    Try to parse stdout as JSON first, fall back to raw string.
    Returns (result, format) where format is 'json' or 'text'.
    """
    stripped = stdout.strip()
    if not stripped:
        return None, "empty"
    try:
        import json
        parsed = json.loads(stripped)
        return parsed, "json"
    except (json.JSONDecodeError, ValueError):
        return stripped, "text"


def _detect_row_count(result: any) -> int | None:
    """Best-effort row count from common output shapes."""
    if isinstance(result, list):
        return len(result)
    if isinstance(result, dict) and "rows" in result:
        return len(result["rows"])
    return None


# ── Entrypoint ────────────────────────────────────────────────────────────────

async def execute_data_code(code: str, timeout: float = 15.0) -> SandboxResult:
    """
    Prepends the pandas preamble to the generated code and runs it
    in the sandbox. Gives a longer timeout than the plain code sandbox
    since data operations can be slower.
    """
    full_code = PANDAS_PREAMBLE + "\n" + code
    logger.info("data_executor: running code in sandbox")
    result = await run_code(full_code, timeout=timeout)

    if result.warnings:
        logger.warning(f"data_executor sandbox warnings: {result.warnings}")

    if not result.success:
        logger.error(f"data_executor failed (exit {result.exit_code}): {result.stderr}")
    else:
        parsed, fmt = _parse_output(result.stdout)
        row_count = _detect_row_count(parsed)
        logger.info(f"data_executor: success — format={fmt}, row_count={row_count}")

    return result


async def execute_data_code_parsed(code: str, timeout: float = 15.0) -> dict:
    """
    Higher-level wrapper — returns a structured dict instead of SandboxResult.
    Used by app/agents/data.py so it doesn't need to know about SandboxResult.
    """
    result = await execute_data_code(code, timeout=timeout)

    if not result.success:
        return {
            "success": False,
            "error": result.stderr,
            "result": None,
            "format": "error",
            "row_count": None,
            "warnings": result.warnings,
        }

    parsed, fmt = _parse_output(result.stdout)
    row_count = _detect_row_count(parsed)

    return {
        "success": True,
        "error": None,
        "result": parsed,
        "format": fmt,
        "row_count": row_count,
        "warnings": result.warnings,
    }