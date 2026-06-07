# app/agents/data.py
import logging

from pydantic import BaseModel, Field

from app.agents.models import DataOutput
from app.llm import call_structured
from app.tools.data_executor import execute_data_code_parsed

logger = logging.getLogger(__name__)


# ── Internal models ───────────────────────────────────────────────────────────

class DataPlan(BaseModel):
    steps: list[str] = Field(description="Ordered steps to answer the instruction using pandas")
    expected_output_format: str = Field(description="e.g. 'json', 'scalar', 'table'")


class GeneratedDataCode(BaseModel):
    code: str = Field(description="Python code using pandas. Use print() for output.")


class DataInterpretation(BaseModel):
    summary: str = Field(description="Human-readable interpretation of the result")


# ── Plan ──────────────────────────────────────────────────────────────────────

async def plan_data_task(instruction: str) -> DataPlan:
    return await call_structured(
        system=(
            "You are a data analyst. Given an instruction, produce an ordered "
            "plan of steps to solve it using pandas and numpy. "
            "Specify the expected output format. "
            "Reply only in JSON matching the schema."
        ),
        user=instruction,
        schema=DataPlan,
    )


# ── Codegen ───────────────────────────────────────────────────────────────────

async def generate_data_code(instruction: str, plan: DataPlan) -> GeneratedDataCode:
    steps_text = "\n".join(f"{i+1}. {s}" for i, s in enumerate(plan.steps))
    return await call_structured(
        system=(
            "You are a Python data engineer. "
            "pandas, numpy, json, and StringIO are already imported — do not import them. "
            "Do not use os, sys, subprocess, requests, or any file I/O. "
            "Print your final result using print() as JSON or a plain value. "
            "Reply only in JSON matching the schema."
        ),
        user=(
            f"Instruction: {instruction}\n\n"
            f"Plan:\n{steps_text}\n\n"
            f"Expected output format: {plan.expected_output_format}"
        ),
        schema=GeneratedDataCode,
    )


# ── Interpret ─────────────────────────────────────────────────────────────────

async def interpret_result(
    instruction: str,
    result: any,
    fmt: str,
) -> DataInterpretation:
    return await call_structured(
        system=(
            "You are a data analyst. Given the original instruction and the "
            "raw result of a data operation, write a clear human-readable summary "
            "of what the result means. "
            "Reply only in JSON matching the schema."
        ),
        user=(
            f"Instruction: {instruction}\n\n"
            f"Result format: {fmt}\n"
            f"Result: {result}"
        ),
        schema=DataInterpretation,
    )


# ── Entrypoint ────────────────────────────────────────────────────────────────

async def run_data_agent(instruction: str, event_queue=None) -> DataOutput:
    logger.info(f"data_agent: starting — {instruction!r}")

    # Step 1 — plan
    try:
        plan = await plan_data_task(instruction)
        logger.info(f"data_agent: plan — {plan.steps}")
    except Exception as e:
        logger.error(f"data_agent: planning failed — {e}")
        return DataOutput(result=None, format="error", row_count=None)

    # Step 2 — codegen
    try:
        generated = await generate_data_code(instruction, plan)
    except Exception as e:
        logger.error(f"data_agent: codegen failed — {e}")
        return DataOutput(result=None, format="error", row_count=None)

    # Step 3 — execute
    execution = await execute_data_code_parsed(generated.code)
    logger.info(f"data_agent: execution — success={execution['success']}, format={execution['format']}")

    if not execution["success"]:
        logger.error(f"data_agent: execution failed — {execution['error']}")
        return DataOutput(
            result=f"Execution failed: {execution['error']}",
            format="error",
            row_count=None,
        )

    # Step 4 — interpret
    try:
        interpretation = await interpret_result(
            instruction=instruction,
            result=execution["result"],
            fmt=execution["format"],
        )
        summary = interpretation.summary
    except Exception as e:
        logger.warning(f"data_agent: interpretation failed — {e}, using raw result")
        summary = str(execution["result"])

    return DataOutput(
        result=summary,
        format=execution["format"],
        row_count=execution["row_count"],
    )