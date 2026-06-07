# app/router/decomposer.py
import logging

from pydantic import BaseModel, Field

from app.agents.models import AgentType, RoutingDecision, SubTask
from app.llm import call_structured
from app.router.classifier import ClassificationResult, TaskCategory

logger = logging.getLogger(__name__)


# ── Internal models ───────────────────────────────────────────────────────────

class DecomposedTask(BaseModel):
    tasks: list[SubTask]
    reasoning: str = Field(description="Why the task was split this way")


# ── Single-agent shortcut ─────────────────────────────────────────────────────

def _single_agent_decision(
    task: str,
    classification: ClassificationResult,
) -> RoutingDecision:
    """Skip the LLM call when classification is unambiguously a single agent."""
    category_to_agent = {
        TaskCategory.RESEARCH: AgentType.RESEARCH,
        TaskCategory.CODE: AgentType.CODE,
        TaskCategory.DATA: AgentType.DATA,
    }
    agent = category_to_agent[classification.category]
    return RoutingDecision(
        tasks=[SubTask(agent=agent, instruction=task, depends_on=[])],
        reasoning=f"Single agent ({agent}) selected directly from classification.",
    )


# ── Multi-agent decomposition ─────────────────────────────────────────────────

async def _decompose_mixed(task: str, classification: ClassificationResult) -> RoutingDecision:
    result = await call_structured(
        system=(
            "You are a task decomposer for a multi-agent AI system. "
            "Available agents:\n"
            "- research: web search, summaries, explanations\n"
            "- code: writing and running Python code\n"
            "- data: pandas data analysis and statistics\n\n"
            "Break the user task into subtasks, one per agent needed. "
            "Each subtask must have:\n"
            "  - agent: one of 'research', 'code', 'data'\n"
            "  - instruction: a clear, self-contained instruction for that agent\n"
            "  - depends_on: list of subtask indexes this task must wait for "
            "(empty list means it can start immediately)\n\n"
            "Only add dependencies when the output of one task is genuinely needed "
            "as input to another. Independent tasks should run in parallel. "
            "Reply only in JSON matching the schema."
        ),
        user=(
            f"Task: {task}\n\n"
            f"Classification reasoning: {classification.reasoning}"
        ),
        schema=DecomposedTask,
    )

    return RoutingDecision(tasks=result.tasks, reasoning=result.reasoning)


# ── Entrypoint ────────────────────────────────────────────────────────────────

async def decompose_task(
    task: str,
    classification: ClassificationResult,
) -> RoutingDecision:
    logger.info(f"decomposer: category={classification.category}")

    # Unknown — wrap as research and let it try
    if classification.category == TaskCategory.UNKNOWN:
        logger.warning("decomposer: unknown category, defaulting to research")
        return RoutingDecision(
            tasks=[SubTask(agent=AgentType.RESEARCH, instruction=task, depends_on=[])],
            reasoning="Category unknown, defaulting to research agent.",
        )

    # Single agent — no LLM call needed
    if classification.category != TaskCategory.MIXED:
        decision = _single_agent_decision(task, classification)
        logger.info(f"decomposer: single agent — {decision.tasks[0].agent}")
        return decision

    # Mixed — decompose with LLM
    logger.info("decomposer: mixed task, calling LLM for decomposition")
    decision = await _decompose_mixed(task, classification)
    logger.info(
        f"decomposer: {len(decision.tasks)} subtasks — "
        + ", ".join(f"{t.agent}(deps={t.depends_on})" for t in decision.tasks)
    )
    return decision