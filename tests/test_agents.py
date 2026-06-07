# tests/test_agents.py
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.agents.research import run_research

from app.agents.code import run_code_agent
from app.agents.data import run_data_agent
from app.agents.models import CodeOutput, DataOutput, ResearchOutput
from app.tools.code_sandbox import SandboxResult

# ── Helpers ───────────────────────────────────────────────────────────────────

def make_structured_mock(data: dict):
    """Returns an AsyncMock that yields a MagicMock with dict keys as attributes."""
    mock = MagicMock()
    for key, value in data.items():
        setattr(mock, key, value)
    return AsyncMock(return_value=mock)


def make_sandbox_result(stdout="", stderr="", exit_code=0, warnings=None):
    return SandboxResult(
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        warnings=warnings or [],
    )


# ── research agent ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_research_agent_returns_research_output():
    async def fake_stream(*args, **kwargs):
        for chunk in ["Paris ", "is the capital."]:
            yield chunk

    with patch("app.agents.research.call_structured") as mock_structured, \
         patch("app.agents.research.stream_text", side_effect=fake_stream):

        mock_structured.side_effect = [
            # plan_queries call
            MagicMock(queries=["What is the capital of France?"]),
            # synthesize call
            MagicMock(summary="Paris is the capital of France.", sources=["What is the capital of France?"], confidence=0.95),
        ]

        result = await run_research("Tell me about the capital of France.")

    assert isinstance(result, ResearchOutput)
    assert result.confidence == 0.95
    assert "Paris" in result.summary


@pytest.mark.asyncio
async def test_research_agent_fallback_on_plan_failure():
    with patch("app.agents.research.call_structured", side_effect=Exception("LLM down")):
        result = await run_research("Some instruction")

    assert isinstance(result, ResearchOutput)
    assert result.confidence == 0.0
    assert result.summary != ""


@pytest.mark.asyncio
async def test_research_agent_partial_search_failure():
    """One query fails, one succeeds — synthesis should still work."""
    call_count = 0

    async def flaky_stream(system, user, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise Exception("Search failed")
        yield "Some result"

    with patch("app.agents.research.call_structured") as mock_structured, \
         patch("app.agents.research.stream_text", side_effect=flaky_stream):

        mock_structured.side_effect = [
            MagicMock(queries=["query one", "query two"]),
            MagicMock(summary="Partial summary.", sources=["query two"], confidence=0.6),
        ]

        result = await run_research("Research something")

    assert isinstance(result, ResearchOutput)
    assert result.confidence == 0.6


# ── code agent ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_code_agent_success_on_first_run():
    with patch("app.agents.code.call_structured") as mock_structured, \
         patch("app.agents.code.run_code", return_value=make_sandbox_result(stdout="42\n")):

        mock_structured.return_value = MagicMock(
            code="print(6 * 7)",
            language="python",
            explanation="Multiplies 6 by 7.",
        )

        result = await run_code_agent("Compute 6 times 7.")

    assert isinstance(result, CodeOutput)
    assert result.code == "print(6 * 7)"
    assert result.language == "python"


@pytest.mark.asyncio
async def test_code_agent_self_corrects_on_failure():
    sandbox_results = [
        make_sandbox_result(stderr="NameError: name 'x' is not defined", exit_code=1),
        make_sandbox_result(stdout="corrected output\n", exit_code=0),
    ]

    with patch("app.agents.code.call_structured") as mock_structured, \
         patch("app.agents.code.run_code", side_effect=sandbox_results):

        mock_structured.side_effect = [
            MagicMock(code="print(x)", language="python", explanation="Bad code."),
            MagicMock(code="print(42)", explanation="Fixed code."),
        ]

        result = await run_code_agent("Print a number.")

    assert isinstance(result, CodeOutput)
    assert result.code == "print(42)"


@pytest.mark.asyncio
async def test_code_agent_returns_best_effort_on_double_failure():
    sandbox_fail = make_sandbox_result(stderr="SyntaxError", exit_code=1)

    with patch("app.agents.code.call_structured") as mock_structured, \
         patch("app.agents.code.run_code", return_value=sandbox_fail):

        mock_structured.side_effect = [
            MagicMock(code="bad code", language="python", explanation="First attempt."),
            MagicMock(code="still bad", explanation="Second attempt."),
        ]

        result = await run_code_agent("Do something.")

    assert isinstance(result, CodeOutput)
    assert "SyntaxError" in result.explanation


@pytest.mark.asyncio
async def test_code_agent_handles_codegen_failure():
    with patch("app.agents.code.call_structured", side_effect=Exception("LLM timeout")):
        result = await run_code_agent("Compute something.")

    assert isinstance(result, CodeOutput)
    assert result.code == ""
    assert "failed" in result.explanation.lower()


# ── data agent ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_data_agent_returns_data_output():
    execution_result = {
        "success": True,
        "error": None,
        "result": {"mean": 42.0},
        "format": "json",
        "row_count": None,
        "warnings": [],
    }

    with patch("app.agents.data.call_structured") as mock_structured, \
         patch("app.agents.data.execute_data_code_parsed", return_value=execution_result):

        mock_structured.side_effect = [
            MagicMock(steps=["Load data", "Compute mean"], expected_output_format="json"),
            MagicMock(code="print({'mean': 42.0})"),
            MagicMock(summary="The mean value is 42.0."),
        ]

        result = await run_data_agent("Compute the mean of the dataset.")

    assert isinstance(result, DataOutput)
    assert result.format == "json"
    assert "42" in result.result


@pytest.mark.asyncio
async def test_data_agent_handles_execution_failure():
    execution_result = {
        "success": False,
        "error": "KeyError: 'column_x'",
        "result": None,
        "format": "error",
        "row_count": None,
        "warnings": [],
    }

    with patch("app.agents.data.call_structured") as mock_structured, \
         patch("app.agents.data.execute_data_code_parsed", return_value=execution_result):

        mock_structured.side_effect = [
            MagicMock(steps=["Load data", "Access column"], expected_output_format="json"),
            MagicMock(code="print(df['column_x'].mean())"),
        ]

        result = await run_data_agent("Get mean of column_x.")

    assert isinstance(result, DataOutput)
    assert result.format == "error"
    assert "KeyError" in result.result


@pytest.mark.asyncio
async def test_data_agent_handles_planning_failure():
    with patch("app.agents.data.call_structured", side_effect=Exception("LLM down")):
        result = await run_data_agent("Analyze something.")

    assert isinstance(result, DataOutput)
    assert result.format == "error"
    assert result.result is None


@pytest.mark.asyncio
async def test_data_agent_degrades_gracefully_on_interpretation_failure():
    execution_result = {
        "success": True,
        "error": None,
        "result": [1, 2, 3],
        "format": "json",
        "row_count": 3,
        "warnings": [],
    }

    with patch("app.agents.data.call_structured") as mock_structured, \
         patch("app.agents.data.execute_data_code_parsed", return_value=execution_result):

        mock_structured.side_effect = [
            MagicMock(steps=["Load", "Filter"], expected_output_format="json"),
            MagicMock(code="print([1,2,3])"),
            Exception("Interpretation failed"),  # third call raises
        ]

        result = await run_data_agent("Filter some data.")

    assert isinstance(result, DataOutput)
    assert result.row_count == 3
    assert result.result is not None