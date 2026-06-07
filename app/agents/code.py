# app/agents/code.py
import logging

from pydantic import BaseModel, Field

from app.agents.models import CodeOutput
from app.llm import call_structured
from app.tools.code_sandbox import run_code

logger = logging.getLogger(__name__)


# ── Internal models ───────────────────────────────────────────────────────────

class GeneratedCode(BaseModel):
    code: str
    language: str = Field(default="python")
    explanation: str


class CorrectionInput(BaseModel):
    code: str
    explanation: str


# ── Codegen ───────────────────────────────────────────────────────────────────

async def generate_code(instruction: str) -> GeneratedCode:
    return await call_structured(
        system=(
            "You are an expert Python developer. "
            "Given an instruction, write clean, working Python code. "
            "Do not use os, sys, subprocess, socket, or any networking libraries. "
            "Output only print() statements for results — no file I/O. "
            "Reply only in JSON matching the schema."
        ),
        user=instruction,
        schema=GeneratedCode,
    )


# ── Self-correction ───────────────────────────────────────────────────────────

async def correct_code(
    original_code: str,
    error: str,
    instruction: str,
) -> CorrectionInput:
    return await call_structured(
        system=(
            "You are an expert Python debugger. "
            "You will receive code that failed, the error it produced, "
            "and the original instruction. Fix the code. "
            "Reply only in JSON matching the schema."
        ),
        user=(
            f"Instruction: {instruction}\n\n"
            f"Failing code:\n{original_code}\n\n"
            f"Error:\n{error}"
        ),
        schema=CorrectionInput,
    )


# ── Entrypoint ────────────────────────────────────────────────────────────────

async def run_code_agent(instruction: str, event_queue=None) -> CodeOutput:
    logger.info(f"code_agent: starting — {instruction!r}")

    # Step 1 — generate
    try:
        generated = await generate_code(instruction)
    except Exception as e:
        logger.error(f"code_agent: codegen failed — {e}")
        return CodeOutput(
            code="",
            language="python",
            explanation=f"Code generation failed: {e}",
        )

    # Step 2 — run in sandbox
    result = await run_code(generated.code)
    logger.info(f"code_agent: first run — success={result.success}")

    if result.success:
        return CodeOutput(
            code=generated.code,
            language=generated.language,
            explanation=generated.explanation,
        )

    # Step 3 — self-correct once
    logger.warning("code_agent: first run failed, attempting self-correction")
    logger.warning(f"code_agent: stderr — {result.stderr!r}")

    try:
        corrected = await correct_code(
            original_code=generated.code,
            error=result.stderr,
            instruction=instruction,
        )
    except Exception as e:
        logger.error(f"code_agent: self-correction failed — {e}")
        return CodeOutput(
            code=generated.code,
            language="python",
            explanation=f"Code ran with errors and correction failed: {e}\nOriginal error: {result.stderr}",
        )

    # Step 4 — run corrected code
    corrected_result = await run_code(corrected.code)
    logger.info(f"code_agent: corrected run — success={corrected_result.success}")

    if corrected_result.success:
        return CodeOutput(
            code=corrected.code,
            language="python",
            explanation=corrected.explanation,
        )

    # Both attempts failed — return best effort
    logger.error("code_agent: both attempts failed")
    return CodeOutput(
        code=corrected.code,
        language="python",
        explanation=(
            f"Code could not be fixed automatically.\n"
            f"First error: {result.stderr}\n"
            f"Second error: {corrected_result.stderr}"
        ),
    )