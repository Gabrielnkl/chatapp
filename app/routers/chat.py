# app/routers/chat.py
import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.db.base import get_db
from app.db.models import Conversation, Message, User
from app.dispatcher import run_dispatch
from app.memory.embeddings import embed
from app.memory.extractor import extract_memories
from app.memory.store import retrieve_relevant, save_memory
from app.state import run_store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])

MAX_ACTIVE_STREAMS = 10
STREAM_TIMEOUT = 300  # 5 minutes


# ── Schemas ───────────────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    conversation_id: int
    message: str


class ChatResponse(BaseModel):
    run_id: str


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _get_conversation(
    conversation_id: int,
    user_id: int,
    db: AsyncSession,
) -> Conversation:
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
            Conversation.deleted_at.is_(None),
        )
    )
    conversation = result.scalar_one_or_none()
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


async def _fetch_context(
    conversation_id: int,
    db: AsyncSession,
) -> dict:
    """Fetch last 10 messages to build context for the dispatcher."""
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(10)
    )
    messages = list(reversed(result.scalars().all()))
    return {
        "history": [
            {"role": m.role, "content": m.content}
            for m in messages
        ]
    }


async def _save_message(
    db: AsyncSession,
    conversation_id: int,
    role: str,
    content: str,
    agent_events: dict | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        agent_events=agent_events or {},
        created_at=datetime.now(timezone.utc),
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)
    return message


async def _save_turn_memories(user_id: int, user_message: str, assistant_response: str) -> None:
    try:
        memories = await extract_memories(user_message, assistant_response)
        if not memories:
            return

        embeddings = await asyncio.gather(*(embed(m) for m in memories))

        from app.db.base import AsyncSessionLocal

        async with AsyncSessionLocal() as save_db:
            for content, vector in zip(memories, embeddings):
                await save_memory(save_db, user_id=user_id, content=content, embedding=vector)
    except Exception as e:
        logger.error(f"chat: failed to save memories — {e}")


# ── SSE formatter ─────────────────────────────────────────────────────────────

def _sse(data: dict) -> str:
    event_name = data.get("event")
    if event_name:
        return f"event: {event_name}\n" f"data: {json.dumps(data)}\n\n"
    return f"data: {json.dumps(data)}\n\n"


# ── POST /api/chat ────────────────────────────────────────────────────────────

@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    # Guard: max active streams per user
    active = run_store.count_active_for_user(current_user.id)
    if active >= MAX_ACTIVE_STREAMS:
        raise HTTPException(
            status_code=429,
            detail=f"Too many active streams ({active}/{MAX_ACTIVE_STREAMS}). Wait for one to finish.",
        )

    # 1 — verify conversation belongs to user
    await _get_conversation(request.conversation_id, current_user.id, db)

    # 2 — save user message
    await _save_message(
        db=db,
        conversation_id=request.conversation_id,
        role="user",
        content=request.message,
    )

    # 3 — retrieve relevant memories and fetch recent context
    memories = []
    try:
        query_embedding = await embed(request.message)
        memories = await retrieve_relevant(db, current_user.id, query_embedding, limit=5)
    except Exception as e:
        logger.warning(f"chat: memory retrieval failed, continuing without memories — {e}")

    context = await _fetch_context(request.conversation_id, db)
    if memories:
        context["memories"] = memories
    context["user_id"] = current_user.id

    # 4 — create run
    run_id = str(uuid.uuid4())
    queue = run_store.create(
        run_id,
        current_user.id,
        request.conversation_id,
        request.message,
    )


    # 5 — launch dispatch as background task (non-blocking)
    asyncio.create_task(
        run_dispatch(
            task=request.message,
            context=context,
            event_queue=queue,
        )
    )

    logger.info(f"chat: dispatched run {run_id!r} for user {current_user.id}")
    return ChatResponse(run_id=run_id)


# ── GET /api/stream/:run_id ───────────────────────────────────────────────────

@router.get("/stream/{run_id}")
async def stream(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    entry = run_store.get(run_id)

    if entry is None:
        raise HTTPException(status_code=404, detail="Run not found")

    if entry.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your run")

    async def event_generator():
        collected_events = []
        final_answer = None

        try:
            deadline = asyncio.get_event_loop().time() + STREAM_TIMEOUT

            while True:
                remaining = deadline - asyncio.get_event_loop().time()
                if remaining <= 0:
                    yield _sse({"event": "error", "detail": "Stream timed out"})
                    break

                try:
                    event = await asyncio.wait_for(
                        entry.queue.get(),
                        timeout=min(remaining, 30.0),
                    )
                except asyncio.TimeoutError:
                    # Send keepalive so the connection stays open
                    yield ": keepalive\n\n"
                    continue

                collected_events.append(event)
                yield _sse(event)

                if event.get("event") == "final":
                    final_answer = event.get("answer", "")
                    break
        finally:
            if final_answer is not None:
                try:
                    from app.db.base import AsyncSessionLocal
                    async with AsyncSessionLocal() as save_db:
                        await _save_message(
                            db=save_db,
                            conversation_id=entry.conversation_id,
                            role="assistant",
                            content=final_answer,
                            agent_events={"events": collected_events},
                        )
                except Exception as e:
                    logger.error(f"stream: failed to save assistant message — {e}")

                asyncio.create_task(
                    _save_turn_memories(entry.user_id, entry.task, final_answer)
                )

            run_store.mark_done(run_id)
            run_store.cleanup_done()
                
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disables nginx buffering
        },
    )