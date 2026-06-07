# app/agents/research.py
import asyncio
import logging

from pydantic import BaseModel, Field

from app.agents.models import ResearchOutput
from app.llm import call_structured, stream_text

logger = logging.getLogger(__name__)


# ── Internal models ───────────────────────────────────────────────────────────

class SearchQuery(BaseModel):
    queries: list[str] = Field(description="List of focused search queries to answer the instruction")


class SearchResult(BaseModel):
    query: str
    content: str
    success: bool
    error: str | None = None


# ── Query planning ────────────────────────────────────────────────────────────

async def plan_queries(instruction: str) -> list[str]:
    result = await call_structured(
        system=(
            "You are a research planner. Given a research instruction, "
            "decompose it into 2-4 focused search queries. "
            "Reply only in JSON matching the schema."
        ),
        user=instruction,
        schema=SearchQuery,
    )
    return result.queries


# ── Parallel search ───────────────────────────────────────────────────────────

async def execute_query(query: str, event_queue: asyncio.Queue | None = None) -> SearchResult:
    try:
        chunks = []
        async for chunk in stream_text(
            system="You are a research assistant. Answer the query as thoroughly as possible.",
            user=query,
        ):
            chunks.append(chunk)
            if event_queue:
                await event_queue.put({"event": "assistant_chunk", "chunk": chunk, "query": query})
        return SearchResult(query=query, content="".join(chunks), success=True)
    except Exception as e:
        logger.warning(f"Query failed: {query!r} — {e}")
        return SearchResult(query=query, content="", success=False, error=str(e))


async def parallel_search(queries: list[str], event_queue: asyncio.Queue | None = None) -> list[SearchResult]:
    return await asyncio.gather(*[execute_query(q, event_queue) for q in queries])


# ── Synthesis ─────────────────────────────────────────────────────────────────

class SynthesisInput(BaseModel):
    summary: str
    sources: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


async def synthesize(instruction: str, results: list[SearchResult]) -> ResearchOutput:
    successful = [r for r in results if r.success]

    if not successful:
        logger.error("All search queries failed, returning fallback.")
        return _fallback(instruction, results)

    context = "\n\n".join(
        f"Query: {r.query}\nResult: {r.content}"
        for r in successful
    )

    result = await call_structured(
        system=(
            "You are a research synthesizer. Given multiple query results, "
            "produce a coherent summary, list the queries used as sources, "
            "and estimate a confidence score between 0 and 1. "
            "Reply only in JSON matching the schema."
        ),
        user=f"Original instruction: {instruction}\n\nResearch results:\n{context}",
        schema=SynthesisInput,
    )

    return ResearchOutput(
        summary=result.summary,
        sources=result.sources,
        confidence=result.confidence,
    )


def _fallback(instruction: str, results: list[SearchResult]) -> ResearchOutput:
    errors = [r.error for r in results if r.error]
    return ResearchOutput(
        summary=f"Research failed for: {instruction}. Errors: {'; '.join(errors)}",
        sources=[],
        confidence=0.0,
    )


# ── Entrypoint ────────────────────────────────────────────────────────────────

async def run_research(instruction: str, event_queue: asyncio.Queue | None = None) -> ResearchOutput:
    logger.info(f"Research started: {instruction!r}")

    try:
        queries = await plan_queries(instruction)
        logger.info(f"Planned {len(queries)} queries: {queries}")
    except Exception as e:
        logger.error(f"Query planning failed: {e}")
        return _fallback(instruction, [])

    results = await parallel_search(queries, event_queue)

    successful = sum(1 for r in results if r.success)
    logger.info(f"Search complete: {successful}/{len(results)} queries succeeded")

    return await synthesize(instruction, results)