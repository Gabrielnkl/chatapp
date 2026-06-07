# app/agents/retry.py
import asyncio
import logging

logger = logging.getLogger(__name__)


async def with_retry(fn, *args, max_attempts: int = 3, backoff: float = 2.0):
    for attempt in range(max_attempts):
        try:
            return await fn(*args)
        except Exception as e:
            if attempt == max_attempts - 1:
                logger.error(f"retry: all {max_attempts} attempts failed for {fn.__name__!r} — {e}")
                raise
            wait = backoff ** attempt
            logger.warning(
                f"retry: attempt {attempt + 1}/{max_attempts} failed for {fn.__name__!r} — {e} "
                f"— retrying in {wait}s"
            )
            await asyncio.sleep(wait)