# tests/test_chat.py
import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient

from app.state import RunStore
from tests.conftest import TEST_EMAIL, TEST_PASSWORD, register_and_login

# ── Helpers ───────────────────────────────────────────────────────────────────

async def create_conversation(client: AsyncClient, headers: dict) -> int:
    response = await client.post(
        "/api/conversations/",
        params={"title": "Test Chat"},
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()["id"]


def make_dispatch_mock(events: list[dict]):
    """Returns a coroutine that fills the queue with given events."""
    async def fake_dispatch(task, context, event_queue, file_path=None):
        for event in events:
            await event_queue.put(event)
        result = MagicMock()
        result.answer = next(
            (e["answer"] for e in events if e.get("event") == "final"),
            "no answer"
        )
        result.agent_results = []
        return result
    return fake_dispatch


def parse_sse(raw: str) -> list[dict]:
    """Parse raw SSE response body into list of event dicts."""
    events = []
    for line in raw.strip().splitlines():
        line = line.strip()
        if line.startswith("data:"):
            try:
                events.append(json.loads(line[5:].strip()))
            except json.JSONDecodeError:
                pass
    return events


# ── POST /api/chat ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_chat_returns_run_id(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await create_conversation(client, headers)

    events = [
        {"event": "dispatch_started", "task": "Hello"},
        {"event": "final", "answer": "Hi there!"},
    ]

    with patch("app.routers.chat.run_dispatch", side_effect=make_dispatch_mock(events)):
        response = await client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "message": "Hello"},
            headers=headers,
        )

    assert response.status_code == 200
    data = response.json()
    assert "run_id" in data
    assert len(data["run_id"]) == 36  # uuid4 format


@pytest.mark.asyncio
async def test_chat_saves_user_message(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await create_conversation(client, headers)

    events = [{"event": "final", "answer": "Done."}]

    with patch("app.routers.chat.run_dispatch", side_effect=make_dispatch_mock(events)):
        await client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "message": "Save this"},
            headers=headers,
        )

    history = await client.get(
        f"/api/conversations/{conversation_id}/messages/",
        headers=headers,
    )
    assert history.status_code == 200
    messages = history.json()
    assert any(m["role"] == "user" and m["content"] == "Save this" for m in messages)


@pytest.mark.asyncio
async def test_chat_requires_auth(client: AsyncClient):
    response = await client.post(
        "/api/chat",
        json={"conversation_id": 1, "message": "Hello"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_chat_returns_404_for_unknown_conversation(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        "/api/chat",
        json={"conversation_id": 99999, "message": "Hello"},
        headers=headers,
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_chat_rejects_when_max_streams_exceeded(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await create_conversation(client, headers)

    with patch("app.routers.chat.run_store.count_active_for_user", return_value=10):
        response = await client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "message": "Hello"},
            headers=headers,
        )

    assert response.status_code == 429
    assert "active streams" in response.json()["detail"].lower()


# ── GET /api/stream/:run_id ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_stream_returns_all_events(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await create_conversation(client, headers)

    events = [
        {"event": "dispatch_started", "task": "Research AI"},
        {"event": "classified", "category": "research", "confidence": 0.95},
        {"event": "agent_started", "agent": "research", "idx": 0},
        {"event": "agent_done", "agent": "research", "idx": 0, "summary": "Done."},
        {"event": "final", "answer": "AI is fascinating."},
    ]

    with patch("app.routers.chat.run_dispatch", side_effect=make_dispatch_mock(events)):
        chat_response = await client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "message": "Research AI"},
            headers=headers,
        )

    run_id = chat_response.json()["run_id"]

    # Give the background task a moment to fill the queue
    await asyncio.sleep(0.1)

    stream_response = await client.get(f"/api/stream/{run_id}", headers=headers)
    assert stream_response.status_code == 200
    assert stream_response.headers["content-type"] == "text/event-stream; charset=utf-8"

    received = parse_sse(stream_response.text)
    event_types = [e["event"] for e in received]

    assert "dispatch_started" in event_types
    assert "classified" in event_types
    assert "agent_started" in event_types
    assert "agent_done" in event_types
    assert "final" in event_types


@pytest.mark.asyncio
async def test_stream_final_event_is_last(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await create_conversation(client, headers)

    events = [
        {"event": "dispatch_started", "task": "Hello"},
        {"event": "agent_started", "agent": "research", "idx": 0},
        {"event": "agent_done", "agent": "research", "idx": 0, "summary": "Done."},
        {"event": "final", "answer": "The answer."},
    ]

    with patch("app.routers.chat.run_dispatch", side_effect=make_dispatch_mock(events)):
        chat_response = await client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "message": "Hello"},
            headers=headers,
        )

    run_id = chat_response.json()["run_id"]
    await asyncio.sleep(0.1)

    stream_response = await client.get(f"/api/stream/{run_id}", headers=headers)
    received = parse_sse(stream_response.text)

    assert received[-1]["event"] == "final"


@pytest.mark.asyncio
async def test_stream_saves_assistant_message(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await create_conversation(client, headers)

    events = [{"event": "final", "answer": "Assistant reply here."}]

    with patch("app.routers.chat.run_dispatch", side_effect=make_dispatch_mock(events)):
        chat_response = await client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "message": "Trigger"},
            headers=headers,
        )

    run_id = chat_response.json()["run_id"]
    await asyncio.sleep(0.1)

    await client.get(f"/api/stream/{run_id}", headers=headers)

    # Give DB save a moment
    await asyncio.sleep(0.1)

    history = await client.get(
        f"/api/conversations/{conversation_id}/messages/",
        headers=headers,
    )
    messages = history.json()
    assert any(
        m["role"] == "assistant" and m["content"] == "Assistant reply here."
        for m in messages
    )


@pytest.mark.asyncio
async def test_stream_returns_404_for_unknown_run(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    response = await client.get(
        "/api/stream/00000000-0000-0000-0000-000000000000",
        headers=headers,
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_stream_returns_403_for_wrong_user(client: AsyncClient):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await create_conversation(client, headers)

    events = [{"event": "final", "answer": "Done."}]

    with patch("app.routers.chat.run_dispatch", side_effect=make_dispatch_mock(events)):
        chat_response = await client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "message": "Hello"},
            headers=headers,
        )

    run_id = chat_response.json()["run_id"]

    # Register a second user and try to access the first user's stream
    second_token = await register_and_login(client, email=f"other_{TEST_EMAIL}")
    second_headers = {"Authorization": f"Bearer {second_token}"}

    response = await client.get(f"/api/stream/{run_id}", headers=second_headers)
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_stream_requires_auth(client: AsyncClient):
    response = await client.get("/api/stream/some-run-id")
    assert response.status_code == 401