import json
from typing import List

from pydantic import BaseModel, Field

from app.llm import call_structured


class MemoryExtraction(BaseModel):
    memories: list[str] = Field(
        default_factory=list,
        description="A list of memorable facts extracted from the user turn.",
    )


async def extract_memories(message: str, response: str) -> list[str]:
    """Extract 0-3 short memorable facts from a message and assistant response."""
    prompt = (
        "Extract up to 3 short, factual memories from the following user turn and assistant response. "
        "Only return memorable facts that would be useful later, such as the user\'s preferences, identity, role, projects, or ongoing context. "
        "Do not invent new facts. If there are no memorable facts, return an empty list. "
        "Reply only in JSON with a single field `memories`.")

    user_instructions = (
        f"User message:\n{message}\n\n"
        f"Assistant response:\n{response}"
    )

    try:
        result = await call_structured(
            system=prompt,
            user=user_instructions,
            schema=MemoryExtraction,
            model="claude-haiku-4-5",
        )
    except Exception:
        return []

    memories = [m.strip() for m in result.memories if m and m.strip()]
    return memories[:3]
