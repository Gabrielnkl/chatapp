from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import UserMemory


async def save_memory(
    db: AsyncSession,
    user_id: int,
    content: str,
    embedding: list[float],
) -> UserMemory:
    memory = UserMemory(
        user_id=user_id,
        content=content,
        embedding=embedding,
    )
    db.add(memory)
    await db.commit()
    await db.refresh(memory)
    return memory


async def retrieve_relevant(
    db: AsyncSession,
    user_id: int,
    query_embedding: list[float],
    limit: int = 5,
) -> list[str]:
    result = await db.execute(
        select(UserMemory.content)
        .where(UserMemory.user_id == user_id)
        .order_by(UserMemory.embedding.op("<=>")(query_embedding))
        .limit(limit)
    )
    return result.scalars().all()
