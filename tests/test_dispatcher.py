# tests/test_dispatcher.py
import asyncio
from unittest.mock import MagicMock, patch

import pytest

from app.agents.models import AgentType, RoutingDecision, SubTask
from app.dispatcher import run_dispatch
from app.router.classifier import ClassificationResult, TaskCategory

# ── Helpers ───────────────────────────────────────────────────────────────────

def make_classification(
    category: TaskCategory = TaskCategory.RESEARCH,
    confidence: float = 0.95,
    requires_file: bool = False,
) -> ClassificationResult:
    return ClassificationResult(
        category=category,
        confidence=confidence,
        reasoning="Test classification.",
        requires_file=requires_file,
    )


def make_routing_decision(subtasks: list[SubTask], reasoning: str = "Test decomposition.") -> RoutingDecision:
    return RoutingDecision(tasks=subtasks, reasoning=reasoning)


async def drain_queue(queue: asyncio.Queue) -> list[dict]:
    events = []
    while not queue.empty():
        events.append(await queue.get())
    return events


# ── Single agent dispatch ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dispatch_single_research_agent():
    queue = asyncio.Queue()

    classification = make_classification(TaskCategory.RESEARCH)
    decision = make_routing_decision([
        SubTask(agent=AgentType.RESEARCH, instruction="Research quantum computing.", depends_on=[])
    ])

    mock_output = MagicMock()
    mock_output.__str__ = lambda self: "Quantum computing summary."

    with patch("app.dispatcher.classify_task", return_value=classification), \
         patch("app.dispatcher.decompose_task", return_value=decision), \
         patch("app.dispatcher.with_retry", return_value=mock_output):

        response = await run_dispatch("Research quantum computing", {}, queue)

    events = await drain_queue(queue)
    event_types = [e["event"] for e in events]

    assert "dispatch_started" in event_types
    assert "classified" in event_types
    assert "decomposed" in event_types
    assert "agent_started" in event_types
    assert "agent_done" in event_types
    assert "final" in event_types
    assert response.answer == "Quantum computing summary."


@pytest.mark.asyncio
async def test_dispatch_final_event_is_last():
    queue = asyncio.Queue()

    classification = make_classification(TaskCategory.CODE)
    decision = make_routing_decision([
        SubTask(agent=AgentType.CODE, instruction="Write a hello world.", depends_on=[])
    ])

    mock_output = MagicMock()
    mock_output.__str__ = lambda self: "print('hello world')"

    with patch("app.dispatcher.classify_task", return_value=classification), \
         patch("app.dispatcher.decompose_task", return_value=decision), \
         patch("app.dispatcher.with_retry", return_value=mock_output):

        await run_dispatch("Write hello world", {}, queue)

    events = await drain_queue(queue)
    assert events[-1]["event"] == "final"


# ── Parallel tasks ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dispatch_parallel_tasks_both_run():
    queue = asyncio.Queue()

    classification = make_classification(TaskCategory.MIXED)
    decision = make_routing_decision([
        SubTask(agent=AgentType.RESEARCH, instruction="Research the topic.", depends_on=[]),
        SubTask(agent=AgentType.CODE, instruction="Write related code.", depends_on=[]),
    ])

    mock_output = MagicMock()
    mock_output.__str__ = lambda self: "output"

    with patch("app.dispatcher.classify_task", return_value=classification), \
         patch("app.dispatcher.decompose_task", return_value=decision), \
         patch("app.dispatcher.with_retry", return_value=mock_output):

        response = await run_dispatch("Mixed task", {}, queue)

    events = await drain_queue(queue)
    started_agents = [e["agent"] for e in events if e["event"] == "agent_started"]
    done_agents = [e["agent"] for e in events if e["event"] == "agent_done"]

    assert "research" in started_agents
    assert "code" in started_agents
    assert "research" in done_agents
    assert "code" in done_agents
    assert len(response.agent_results) == 2


# ── Dependent tasks ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dispatch_dependent_tasks_correct_order():
    """Task 1 depends on task 0 — task 0 must complete before task 1 starts."""
    queue = asyncio.Queue()

    classification = make_classification(TaskCategory.MIXED)
    decision = make_routing_decision([
        SubTask(agent=AgentType.RESEARCH, instruction="Research first.", depends_on=[]),
        SubTask(agent=AgentType.CODE, instruction="Code based on research.", depends_on=[0]),
    ])

    completed_order = []

    async def fake_retry(fn, instruction):
        agent_name = fn.__name__
        completed_order.append(agent_name)
        output = MagicMock()
        output.__str__ = lambda self: f"{agent_name} output"
        return output

    with patch("app.dispatcher.classify_task", return_value=classification), \
         patch("app.dispatcher.decompose_task", return_value=decision), \
         patch("app.dispatcher.with_retry", side_effect=fake_retry):

        await run_dispatch("Dependent task", {}, queue)

    events = await drain_queue(queue)
    started = [e["idx"] for e in events if e["event"] == "agent_started"]

    # Task 0 must start before task 1
    assert started.index(0) < started.index(1)


@pytest.mark.asyncio
async def test_dispatch_three_level_dependency_chain():
    """A -> B -> C: each must complete before the next starts."""
    queue = asyncio.Queue()

    classification = make_classification(TaskCategory.MIXED)
    decision = make_routing_decision([
        SubTask(agent=AgentType.RESEARCH, instruction="Step A.", depends_on=[]),
        SubTask(agent=AgentType.DATA, instruction="Step B.", depends_on=[0]),
        SubTask(agent=AgentType.CODE, instruction="Step C.", depends_on=[1]),
    ])

    mock_output = MagicMock()
    mock_output.__str__ = lambda self: "output"

    with patch("app.dispatcher.classify_task", return_value=classification), \
         patch("app.dispatcher.decompose_task", return_value=decision), \
         patch("app.dispatcher.with_retry", return_value=mock_output):

        await run_dispatch("Chain task", {}, queue)

    events = await drain_queue(queue)
    started = [e["idx"] for e in events if e["event"] == "agent_started"]

    assert started == [0, 1, 2]


# ── Error handling ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dispatch_classification_failure_pushes_error_event():
    queue = asyncio.Queue()

    with patch("app.dispatcher.classify_task", side_effect=Exception("LLM down")):
        response = await run_dispatch("Some task", {}, queue)

    events = await drain_queue(queue)
    event_types = [e["event"] for e in events]

    assert "error" in event_types
    assert "Classification failed" in response.answer


@pytest.mark.asyncio
async def test_dispatch_requires_file_but_none_provided():
    queue = asyncio.Queue()

    classification = make_classification(TaskCategory.DATA, requires_file=True)

    with patch("app.dispatcher.classify_task", return_value=classification):
        response = await run_dispatch("Analyze my CSV", {}, queue, file_path=None)

    events = await drain_queue(queue)
    error_events = [e for e in events if e["event"] == "error"]

    assert len(error_events) == 1
    assert "file" in error_events[0]["detail"].lower()
    assert "file" in response.answer.lower()


@pytest.mark.asyncio
async def test_dispatch_agent_failure_still_pushes_final_event():
    queue = asyncio.Queue()

    classification = make_classification(TaskCategory.RESEARCH)
    decision = make_routing_decision([
        SubTask(agent=AgentType.RESEARCH, instruction="Research something.", depends_on=[])
    ])

    with patch("app.dispatcher.classify_task", return_value=classification), \
         patch("app.dispatcher.decompose_task", return_value=decision), \
         patch("app.dispatcher.with_retry", side_effect=Exception("Agent crashed")):

        await run_dispatch("Research something", {}, queue)

    events = await drain_queue(queue)
    event_types = [e["event"] for e in events]

    assert "agent_failed" in event_types
    assert "final" in event_types
    assert events[-1]["event"] == "final"


@pytest.mark.asyncio
async def test_dispatch_invalid_graph_pushes_error_event():
    queue = asyncio.Queue()

    classification = make_classification(TaskCategory.MIXED)
    # Task 0 depends on task 1, task 1 depends on task 0 — cycle
    decision = make_routing_decision([
        SubTask(agent=AgentType.RESEARCH, instruction="A.", depends_on=[1]),
        SubTask(agent=AgentType.CODE, instruction="B.", depends_on=[0]),
    ])

    with patch("app.dispatcher.classify_task", return_value=classification), \
         patch("app.dispatcher.decompose_task", return_value=decision):

        response = await run_dispatch("Cyclic task", {}, queue)

    events = await drain_queue(queue)
    event_types = [e["event"] for e in events]

    assert "error" in event_types
    assert "graph" in response.answer.lower() or "cycle" in response.answer.lower()