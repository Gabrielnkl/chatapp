from openai import AsyncOpenAI

from app.config import settings

client = AsyncOpenAI(api_key=settings.openai_api_key)


async def embed(text: str, model: str = "text-embedding-3-small") -> list[float]:
    """Return an embedding vector for the provided text."""
    response = await client.embeddings.create(model=model, input=text)

    if not response.data:
        raise ValueError("Embedding request returned no data")

    embedding = response.data[0].embedding
    if not isinstance(embedding, list):
        raise ValueError("Embedding response returned invalid embedding format")

    return embedding
