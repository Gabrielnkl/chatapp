# app/tools/web_search.py
import asyncio
import logging
from functools import partial

from duckduckgo_search import DDGS

logger = logging.getLogger(__name__)


def _sync_search(query: str, max_results: int) -> list[dict]:
    """Runs in a thread executor — DDGS is synchronous."""
    with DDGS() as ddgs:
        return list(ddgs.text(query, max_results=max_results))


async def web_search(query: str, max_results: int = 5) -> list[dict]:
    """
    Returns a list of dicts with keys: title, href, body.
    Runs the blocking DDGS call in the default thread executor
    so it doesn't block the event loop.
    """
    loop = asyncio.get_running_loop()
    try:
        results = await loop.run_in_executor(
            None,
            partial(_sync_search, query, max_results)
        )
        logger.info(f"web_search: {len(results)} results for {query!r}")
        return results
    except Exception as e:
        logger.error(f"web_search failed for {query!r}: {e}")
        return []