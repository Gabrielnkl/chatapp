import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select

import app.db.base as db_base
from app.db.models import User
from app.memory.extractor import MemoryExtraction, extract_memories
from app.memory.store import retrieve_relevant, save_memory
from tests.conftest import register_and_login


async def create_conversation(client: AsyncClient, headers: dict) -> int:
    response = await client.post(
        "/api/conversations/",
        params={"title": "Memory Test"},
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()["id"]


def make_dispatch_mock(events: list[dict]):
    async def fake_dispatch(task, context, event_queue, file_path=None):
        for event in events:
            await event_queue.put(event)
        result = AsyncMock()
        result.answer = next((e["answer"] for e in events if e.get("event") == "final"), "no answer")
        result.agent_results = []
        return result
    return fake_dispatch


@pytest.mark.asyncio
async def test_extract_memories_parses_structured_response():
    with patch(
        "app.memory.extractor.call_structured",
        new=AsyncMock(return_value=MemoryExtraction(memories=["João works in fintech"])),
    ):
        memories = await extract_memories(
            "My name is João and I work in fintech.",
            "Thanks for telling me, João.",
        )

    assert memories == ["João works in fintech"]


@pytest.mark.asyncio
async def test_save_and_retrieve_user_memory(client):
    email = "memory-test@example.com"
    await register_and_login(client, email=email)

    async with db_base.AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        assert user is not None

        await save_memory(
            db,
            user_id=user.id,
            content="João works in fintech",
            embedding=[0.0] * 1536,
        )

        memories = await retrieve_relevant(db, user.id, [0.0] * 1536, limit=5)

    assert memories == ["João works in fintech"]


@pytest.mark.asyncio
async def test_chat_injects_retrieved_memories_into_dispatch_context(client):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    conversation_id = await create_conversation(client, headers)

    events = [{"event": "final", "answer": "Ok."}]

    with patch("app.routers.chat.embed", new=AsyncMock(return_value=[0.0] * 1536)), \
         patch("app.routers.chat.retrieve_relevant", new=AsyncMock(return_value=["João works in fintech"])), \
         patch("app.routers.chat.run_dispatch", side_effect=make_dispatch_mock(events)) as fake_dispatch:
        response = await client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "message": "Hello"},
            headers=headers,
        )

    assert response.status_code == 200
    assert fake_dispatch.call_args is not None
    _, kwargs = fake_dispatch.call_args
    assert kwargs["context"]["memories"] == ["João works in fintech"]
