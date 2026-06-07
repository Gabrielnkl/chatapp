# app/dispatcher.py
import asyncio
import json
import logging
from typing import Any

from pydantic import BaseModel

from app.agents.code import run_code_agent
from app.agents.data import run_data_agent
from app.agents.graph import get_ready_tasks, validate_graph
from app.agents.models import AgentResult, AgentType, FinalResponse
from app.agents.research import run_research
from app.agents.retry import with_retry
from app.router.classifier import classify_task
from app.router.decomposer import decompose_task

logger = logging.getLogger(__name__)


# ── Agent registry ────────────────────────────────────────────────────────────

AGENT_RUNNERS = {
    AgentType.RESEARCH: run_research,
    AgentType.CODE: run_code_agent,
    AgentType.DATA: run_data_agent,
}


# ── Single agent runner ───────────────────────────────────────────────────────

async def _run_agent(
    idx: int,
    agent: AgentType,
    instruction: str,
    event_queue: asyncio.Queue,
) -> AgentResult:
    await event_queue.put({"event": "agent_started", "agent": agent.value, "idx": idx})
    logger.info(f"dispatcher: agent_started — {agent} [{idx}]")

    try:
        runner = AGENT_RUNNERS[agent]
        output = await with_retry(runner, instruction, event_queue)
        result = AgentResult(agent=agent, success=True, output=output)
        await event_queue.put({
            "event": "agent_done",
            "agent": agent.value,
            "idx": idx,
            "summary": str(output)[:200],
        })
        logger.info(f"dispatcher: agent_done — {agent} [{idx}]")
    except Exception as e:
        logger.error(f"dispatcher: agent_failed — {agent} [{idx}] — {e}")
        result = AgentResult(agent=agent, success=False, output=None, error=str(e))
        await event_queue.put({
            "event": "agent_failed",
            "agent": agent.value,
            "idx": idx,
            "error": str(e),
        })

    return result


# ── Graph executor ────────────────────────────────────────────────────────────

async def _execute_graph(
    subtasks: list,
    event_queue: asyncio.Queue,
) -> list[AgentResult]:
    completed_ids: set[int] = set()
    results: dict[int, AgentResult] = {}

    while len(completed_ids) < len(subtasks):
        ready = get_ready_tasks(subtasks, completed_ids)

        if not ready:
            # No progress possible — remaining tasks have unresolvable dependencies
            logger.error("dispatcher: deadlock detected — no ready tasks but graph incomplete")
            break

        # Run all ready tasks in parallel
        batch_results = await asyncio.gather(*[
            _run_agent(idx, subtask.agent, subtask.instruction, event_queue)
            for idx, subtask in ready
        ])

        for (idx, _), result in zip(ready, batch_results):
            completed_ids.add(idx)
            results[idx] = result

    # Return in original subtask order
    return [results[i] for i in range(len(subtasks)) if i in results]


# ── Synthesis ─────────────────────────────────────────────────────────────────

def _format_output(output: Any) -> str:
    if isinstance(output, BaseModel):
        data = output.model_dump()
        if "summary" in data and "sources" in data and "confidence" in data:
            sources = data.get("sources") or []
            sources_text = "\n".join(f"- {src}" for src in sources) if sources else "None"
            return (
                f"{data['summary']}\n\n"
                f"Sources:\n{sources_text}\n\n"
                f"Confidence: {data['confidence']}"
            )
        if "code" in data and "explanation" in data:
            code = data.get("code", "")
            language = data.get("language", "")
            explanation = data.get("explanation", "")
            return (
                f"{explanation}\n\n"
                f"Language: {language}\n\n"
                f"```{language}\n{code}\n```"
            )
        if "result" in data and "format" in data:
            row_count = data.get("row_count")
            row_info = f"\nRow count: {row_count}" if row_count is not None else ""
            return f"Result ({data['format']}):\n{data['result']}{row_info}"
        return json.dumps(data, indent=2)

    return str(output)


def _synthesize(task: str, agent_results: list[AgentResult]) -> str:
    successful = [r for r in agent_results if r.success]

    if not successful:
        return "All agents failed to produce a result."

    if len(successful) == 1:
        return _format_output(successful[0].output)

    parts = []
    for r in successful:
        parts.append(f"[{r.agent.value.upper()}]\n{_format_output(r.output)}")

    return "\n\n".join(parts)


# ── Entrypoint ────────────────────────────────────────────────────────────────

async def run_dispatch(
    task: str,
    context: dict[str, Any],
    event_queue: asyncio.Queue,
    file_path: str | None = None,
) -> FinalResponse:
    logger.info(f"dispatcher: starting — {task!r}")

    memory_snippet = ""
    if memories := context.get("memories"):
        if isinstance(memories, list) and memories:
            memory_snippet = (
                "Relevant memories:\n" + "\n".join(f"- {m}" for m in memories) + "\n\n"
            )
    task = f"{memory_snippet}{task}"

    await event_queue.put({"event": "dispatch_started", "task": task})

    # Step 1 — classify
    try:
        classification = await classify_task(task)
    except Exception as e:
        logger.error(f"dispatcher: classification failed — {e}")
        await event_queue.put({"event": "error", "detail": f"Classification failed: {e}"})
        return FinalResponse(answer=f"Classification failed: {e}", agent_results=[])

    await event_queue.put({
        "event": "classified",
        "category": classification.category.value,
        "confidence": classification.confidence,
    })

    # Step 2 — early exit if file required but not provided
    if classification.requires_file and file_path is None:
        msg = "This task requires a file but none was provided."
        logger.warning(f"dispatcher: {msg}")
        await event_queue.put({"event": "error", "detail": msg})
        return FinalResponse(answer=msg, agent_results=[])

    # Step 3 — decompose
    try:
        decision = await decompose_task(task, classification)
    except Exception as e:
        logger.error(f"dispatcher: decomposition failed — {e}")
        await event_queue.put({"event": "error", "detail": f"Decomposition failed: {e}"})
        return FinalResponse(answer=f"Decomposition failed: {e}", agent_results=[])

    await event_queue.put({
        "event": "decomposed",
        "task_count": len(decision.tasks),
        "reasoning": decision.reasoning,
    })

    # Step 4 — validate graph
    try:
        validate_graph(decision.tasks)
    except ValueError as e:
        logger.error(f"dispatcher: invalid graph — {e}")
        await event_queue.put({"event": "error", "detail": f"Invalid task graph: {e}"})
        return FinalResponse(answer=f"Invalid task graph: {e}", agent_results=[])

    # Step 5 — execute graph
    agent_results = await _execute_graph(decision.tasks, event_queue)

    # Step 6 — synthesize and push final event
    answer = _synthesize(task, agent_results)

    await event_queue.put({"event": "final", "answer": answer})
    logger.info(f"dispatcher: complete — {len(agent_results)} agents ran")

    return FinalResponse(answer=answer, agent_results=agent_results)