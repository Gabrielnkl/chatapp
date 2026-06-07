import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


import uuid

import pytest

from app.db.base import AsyncSessionLocal
from app.db.crud.messages import save_message

TEST_PASSWORD = "strongpassword123"


def unique_email() -> str:
    return f"test_{uuid.uuid4().hex}@example.com"


async def register_and_login(client, email: str | None = None) -> str:
    if email is None:
        email = unique_email()

    await client.post("/api/auth/register", json={"email": email, "password": TEST_PASSWORD})
    response = await client.post("/api/auth/login", json={"email": email, "password": TEST_PASSWORD})
    return response.json()["access_token"]


@pytest.mark.asyncio
async def test_create_and_list_conversation(client):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    create_response = await client.post("/api/conversations/", params={"title": "Test Conversation"}, headers=headers)
    assert create_response.status_code == 200
    data = create_response.json()
    assert data["title"] == "Test Conversation"
    assert isinstance(data["id"], int)

    list_response = await client.get("/api/conversations/", headers=headers)
    assert list_response.status_code == 200
    conversations = list_response.json()
    assert any(conv["id"] == data["id"] and conv["title"] == "Test Conversation" for conv in conversations)


@pytest.mark.asyncio
async def test_delete_conversation(client):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    create_response = await client.post("/api/conversations/", params={"title": "Delete Me"}, headers=headers)
    assert create_response.status_code == 200
    conversation_id = create_response.json()["id"]

    delete_response = await client.delete(f"/api/conversations/{conversation_id}", headers=headers)
    assert delete_response.status_code == 200
    assert delete_response.json()["detail"] == "Conversation deleted"

    list_response = await client.get("/api/conversations/", headers=headers)
    assert list_response.status_code == 200
    assert all(conv["id"] != conversation_id for conv in list_response.json())


@pytest.mark.asyncio
async def test_message_history_returns_saved_message(client):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}

    create_response = await client.post("/api/conversations/", params={"title": "History Test"}, headers=headers)
    assert create_response.status_code == 200
    conversation_id = create_response.json()["id"]

    async with AsyncSessionLocal() as db:
        await save_message(
            db=db,
            conversation_id=conversation_id,
            role="user",
            content="Hello, history!",
            agent_events={"event": "sent"}
        )

    history_response = await client.get(f"/api/conversations/{conversation_id}/messages/", headers=headers)
    assert history_response.status_code == 200
    history = history_response.json()
    assert len(history) == 1
    assert history[0]["content"] == "Hello, history!"
    assert history[0]["role"] == "user"
    assert history[0]["agent_events"] == {"event": "sent"}
