# app/state.py
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


# ── Run entry ─────────────────────────────────────────────────────────────────

@dataclass
class RunEntry:
    queue: asyncio.Queue
    user_id: int
    conversation_id: int
    task: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    done: bool = False

# ── State store ────────────────────────────────────────────────────────────

class RunStore:
    def __init__(self):
        self._runs: dict[str, RunEntry] = {}

    def create(self, run_id: str, user_id: int, conversation_id: int, task: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._runs[run_id] = RunEntry(
            queue=queue,
            user_id=user_id,
            conversation_id=conversation_id,
            task=task,
        )
        logger.info(f"state: created run {run_id!r} for user {user_id}")
        return queue

    def get(self, run_id: str) -> RunEntry | None:
        return self._runs.get(run_id)

    def mark_done(self, run_id: str) -> None:
        entry = self._runs.get(run_id)
        if entry:
            entry.done = True
            logger.info(f"state: marked run {run_id!r} as done")

    def delete(self, run_id: str) -> None:
        if run_id in self._runs:
            del self._runs[run_id]
            logger.info(f"state: deleted run {run_id!r}")

    def active_runs_for_user(self, user_id: int) -> list[str]:
        return [
            run_id
            for run_id, entry in self._runs.items()
            if entry.user_id == user_id and not entry.done
        ]

    def count_active_for_user(self, user_id: int) -> int:
        return len(self.active_runs_for_user(user_id))

    def cleanup_done(self) -> int:
        """Remove all finished runs. Returns count removed."""
        done_ids = [run_id for run_id, entry in self._runs.items() if entry.done]
        for run_id in done_ids:
            del self._runs[run_id]
        if done_ids:
            logger.info(f"state: cleaned up {len(done_ids)} finished runs")
        return len(done_ids)


# ── Singleton ─────────────────────────────────────────────────────────────────

run_store = RunStore()