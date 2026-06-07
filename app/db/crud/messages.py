# [ ] Write app/db/crud/messages.py:
# save_message(conversation_id, role, content, agent_events=None)
# get_history(conversation_id, limit=50) -> list[Message]
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message


async def save_message(db: AsyncSession, conversation_id: int, role: str, content: str, agent_events: dict = None) -> Message:
    new_message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        agent_events=agent_events
    )
    db.add(new_message)
    await db.commit()
    await db.refresh(new_message)
    return new_message

async def get_history(db: AsyncSession, conversation_id: int, limit: int = 50) -> list[Message]:
    result = await db.execute(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at).limit(limit)
    )
    return result.scalars().all()