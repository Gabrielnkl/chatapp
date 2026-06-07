
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.db.base import get_db
from app.db.models import Conversation, User

router = APIRouter(prefix="/api/conversations", tags=["conversations"])

@router.post("/")
async def create_conversation(title: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    new_conversation = Conversation(user_id=current_user.id, title=title)
    db.add(new_conversation)
    await db.commit()
    await db.refresh(new_conversation)
    return {"id": new_conversation.id, "title": new_conversation.title}

@router.get("/")
async def list_conversations(page: int = 1, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    offset = (page - 1) * 20
    result = await db.execute(
        select(Conversation).where(Conversation.user_id == current_user.id, Conversation.deleted_at.is_(None)).offset(offset).limit(20)
    )
    conversations = result.scalars().all()
    return [{"id": conv.id, "title": conv.title} for conv in conversations]

@router.delete("/{conversation_id}")
async def delete_conversation(conversation_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == current_user.id)
    )
    conversation = result.scalars().first()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conversation.deleted_at = datetime.now(timezone.utc)
    await db.commit()
    return {"detail": "Conversation deleted"}