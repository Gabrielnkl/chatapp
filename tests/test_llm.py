# tests/test_llm.py
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import BaseModel

from app.llm import call_structured, stream_text

# ── Schema fixture ────────────────────────────────────────────────────────────

class SampleOutput(BaseModel):
    answer: str
    confidence: float


# ── call_structured ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_call_structured_returns_parsed_schema():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text='{"answer": "Paris", "confidence": 0.99}')]
    mock_response.usage = MagicMock(input_tokens=100, output_tokens=20)

    with patch("app.llm.client.messages.create", new=AsyncMock(return_value=mock_response)):
        result = await call_structured(
            system="You are a geography expert. Reply only in JSON.",
            user="What is the capital of France?",
            schema=SampleOutput,
        )

    assert isinstance(result, SampleOutput)
    assert result.answer == "Paris"
    assert result.confidence == 0.99


@pytest.mark.asyncio
async def test_call_structured_raises_on_invalid_json():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="not valid json")]
    mock_response.usage = MagicMock(input_tokens=50, output_tokens=10)

    with patch("app.llm.client.messages.create", new=AsyncMock(return_value=mock_response)):
        with pytest.raises(Exception):  # json.JSONDecodeError or ValidationError
            await call_structured(
                system="Reply in JSON.",
                user="What is 2+2?",
                schema=SampleOutput,
            )


# ── stream_text ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_stream_text_yields_chunks():
    chunks = ["Hello", ", ", "world", "!"]

    async def fake_text_stream():
        for chunk in chunks:
            yield chunk

    mock_stream = MagicMock()
    mock_stream.text_stream = fake_text_stream()
    mock_stream.__aenter__ = AsyncMock(return_value=mock_stream)
    mock_stream.__aexit__ = AsyncMock(return_value=False)

    mock_final = MagicMock()
    mock_final.usage = MagicMock(input_tokens=80, output_tokens=10)
    mock_stream.get_final_message = AsyncMock(return_value=mock_final)

    with patch("app.llm.client.messages.stream", return_value=mock_stream):
        collected = []
        async for chunk in stream_text(system="You are helpful.", user="Say hello."):
            collected.append(chunk)

    assert collected == chunks


@pytest.mark.asyncio
async def test_stream_text_yields_nothing_on_empty_response():
    async def empty_stream():
        return
        yield  # makes it an async generator

    mock_stream = MagicMock()
    mock_stream.text_stream = empty_stream()
    mock_stream.__aenter__ = AsyncMock(return_value=mock_stream)
    mock_stream.__aexit__ = AsyncMock(return_value=False)

    mock_final = MagicMock()
    mock_final.usage = MagicMock(input_tokens=10, output_tokens=0)
    mock_stream.get_final_message = AsyncMock(return_value=mock_final)

    with patch("app.llm.client.messages.stream", return_value=mock_stream):
        collected = []
        async for chunk in stream_text(system="You are helpful.", user="Say nothing."):
            collected.append(chunk)

    assert collected == []